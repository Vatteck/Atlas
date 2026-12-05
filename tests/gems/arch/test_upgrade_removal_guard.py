from unittest import TestCase
from unittest.mock import MagicMock, patch

from atlas.gems.arch.controller import ArchManager


def _stub_manager():
    """The attributes _remove_transaction_packages actually reads. Calling the method
    unbound keeps this focused on the guard rather than on constructing an ArchManager."""
    stub = MagicMock()
    stub.logger = MagicMock()
    stub.i18n = {
        'error': 'error',
        'warning': 'warning',
        'proceed': 'proceed',
        'cancel': 'cancel',
        'arch.upgrade.error.remove_refused': '{} / {}',
        'arch.upgrade.error.remove_protected': '{}',
        'arch.upgrade.remove_confirm': 'This upgrade will remove: {}',
    }
    return stub


class UpgradeRemovalGuardTest(TestCase):
    """Update All must never remove a package the system needs in order to boot.

    On 2026-09-09 it removed linux-cachyos, mkinitcpio and limine-mkinitcpio-hook. The
    existing guard is reverse-dependency based and could not catch it: nothing depends on a
    kernel, so it is a leaf and passed the check.
    """

    def test_refuses_to_remove_a_protected_package(self):
        handler = MagicMock()

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected', return_value={'linux-cachyos'}), \
             patch('atlas.gems.arch.pacman.remove_several') as remove_several:
            result = ArchManager._remove_transaction_packages(_stub_manager(),
                                                              to_remove={'linux-cachyos'},
                                                              handler=handler,
                                                              root_password=None)

        self.assertFalse(result, 'the removal must not be reported as successful')
        remove_several.assert_not_called()

    def test_refuses_the_actual_2026_09_09_removal_set(self):
        # The exact set pacman was asked to remove, from /var/log/pacman.log. Whatever the
        # conflict logic decides, this transaction must never reach the disk again.
        incident = {'cachyos-gaming-meta', 'linux-cachyos-headers', 'winetricks', 'mkinitcpio',
                    'linux-cachyos-nvidia-open', 'cachyos-gaming-applications', 'wine',
                    'ntsync-autoload', 'protontricks', 'linux-cachyos', 'limine-mkinitcpio-hook'}
        handler = MagicMock()

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected',
                   return_value={'linux-cachyos', 'mkinitcpio'}), \
             patch('atlas.gems.arch.pacman.remove_several') as remove_several:
            result = ArchManager._remove_transaction_packages(_stub_manager(),
                                                              to_remove=incident,
                                                              handler=handler,
                                                              root_password=None)

        self.assertFalse(result)
        remove_several.assert_not_called()

    def test_allows_an_ordinary_leaf_package_through(self):
        # The guard must not block legitimate removals — over-blocking would break upgrades.
        handler = MagicMock()
        handler.handle_simple.return_value = (True, '')

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected', return_value={'linux-cachyos'}), \
             patch('atlas.gems.arch.pacman.clear_caches'), \
             patch('atlas.gems.arch.pacman.remove_several') as remove_several:
            result = ArchManager._remove_transaction_packages(_stub_manager(),
                                                              to_remove={'some-old-font'},
                                                              handler=handler,
                                                              root_password=None)

        self.assertTrue(result)
        remove_several.assert_called_once()


class UpgradeRemovalConfirmationTest(TestCase):
    """An upgrade that deletes packages must say so and get consent first.

    Update All removed eleven packages on 2026-09-09 with no prompt at all. Even with the
    conflict logic corrected, removals during an upgrade deserve an explicit yes.
    """

    def test_aborts_when_the_user_declines(self):
        handler = MagicMock()
        handler.watcher.request_confirmation.return_value = False

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected', return_value=set()), \
             patch('atlas.gems.arch.pacman.remove_several') as remove_several:
            result = ArchManager._remove_transaction_packages(_stub_manager(),
                                                              to_remove={'some-old-font'},
                                                              handler=handler,
                                                              root_password=None)

        self.assertFalse(result)
        remove_several.assert_not_called()

    def test_names_every_package_in_the_prompt(self):
        # A prompt that does not say what will be deleted is not consent.
        handler = MagicMock()
        handler.watcher.request_confirmation.return_value = False

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected', return_value=set()), \
             patch('atlas.gems.arch.pacman.remove_several'):
            ArchManager._remove_transaction_packages(_stub_manager(),
                                                     to_remove={'some-old-font', 'stale-lib'},
                                                     handler=handler,
                                                     root_password=None)

        body = handler.watcher.request_confirmation.call_args.kwargs['body']
        self.assertIn('some-old-font', body)
        self.assertIn('stale-lib', body)

    def test_proceeds_when_the_user_accepts(self):
        handler = MagicMock()
        handler.watcher.request_confirmation.return_value = True
        handler.handle_simple.return_value = (True, '')

        with patch('atlas.gems.arch.pacman.map_required_by', return_value={}), \
             patch('atlas.gems.arch.protected.system_protected', return_value=set()), \
             patch('atlas.gems.arch.pacman.clear_caches'), \
             patch('atlas.gems.arch.pacman.remove_several') as remove_several:
            result = ArchManager._remove_transaction_packages(_stub_manager(),
                                                              to_remove={'some-old-font'},
                                                              handler=handler,
                                                              root_password=None)

        self.assertTrue(result)
        self.assertIs(handler.watcher.request_confirmation.call_args.kwargs['require_explicit'], True)
        remove_several.assert_called_once()
