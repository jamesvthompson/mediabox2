"""Exercise the operator's actual menus without touching Docker or private settings."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import mediabox
import settings


class Menu(unittest.TestCase):
    apps = settings.catalog()

    def edit(self, current, *answers):
        self.output = StringIO()
        with patch('mediabox.shutil.which',return_value=None), redirect_stdout(self.output), \
             patch('sys.stdin.isatty',return_value=True), patch('builtins.input',side_effect=answers):
            return mediabox.edit(current,self.apps)

    def test_text_numbers_follow_display_order(self):
        self.assertEqual(self.edit(['plex'],'1'), ['plex'])
        with self.assertRaises(mediabox.Cancel):
            self.edit(['plex'],'2')
        self.assertEqual(self.edit(['plex'],'3','bazarr','1','1'), ['plex','bazarr'])

    def test_empty_selection_stays_in_editor(self):
        self.assertEqual(self.edit([],'apply','media servers','jellyfin','done','apply'), ['jellyfin'])
        self.assertIn('Choose one of the numbers',self.output.getvalue())

    def test_individual_custom_selections(self):
        for key,meta in self.apps.items():
            with self.subTest(key=key):
                expected = settings.resolve([key],self.apps)
                confirm = ['add'] if len(expected)>1 else []
                selected = self.edit([],meta['category'],key,*confirm,'done','apply')
                self.assertEqual(selected,expected)
                self.assertIn('[x]',self.output.getvalue())

    def test_conflicts_require_explicit_replacement(self):
        for before,after in settings.EXCLUSIVE:
            with self.subTest(service=after):
                group = self.apps[after]['category']
                self.assertEqual(self.edit([before],group,after,'','done','apply'),[before])
                self.assertEqual(self.edit([before],group,after,'replace','done','apply'),[after])
                original = [before]
                with self.assertRaises(mediabox.Cancel):
                    self.edit(original,group,after,':q')
                self.assertEqual(original,[before])

    def test_legacy_conflict_can_be_corrected_in_editor(self):
        self.assertEqual(self.edit(['homer','dashy'],'apply','back','utilities',
                                   'dashy','done','apply'), ['homer'])

    def test_required_service_removal_is_confirmed(self):
        current = ['plex','tdarr-node','tdarr']
        self.assertEqual(self.edit(current,'media processing','tdarr','','done','apply'),current)
        self.assertEqual(self.edit(current,'media processing','tdarr','remove','done','apply'),['plex'])
        self.assertEqual(self.edit(['plex'],'media processing','tdarr-node','keep','done','apply'),['plex'])

    def test_whiptail_category_and_escape(self):
        choices = {'Media Servers':'Choose a player','cancel':'Cancel'}
        with patch('mediabox.shutil.which',return_value='whiptail'), \
             patch.dict(os.environ,TERM='xterm'), patch('sys.stdin.isatty',return_value=True), \
             patch('sys.stdout.isatty',return_value=True), \
             patch('mediabox.shutil.get_terminal_size',return_value=os.terminal_size((90,24))), \
             patch('mediabox.subprocess.run',side_effect=[
                 Mock(returncode=0,stderr='Media Servers'),Mock(returncode=255,stderr='')]):
            self.assertEqual(mediabox.pick('Group',choices),'Media Servers')
            with self.assertRaises(mediabox.Cancel):
                mediabox.pick('Group',choices)

    def test_preset_flags_are_not_silently_ignored(self):
        args = Namespace(items=[],preset='essential',server='plex',client=None)
        self.assertEqual(mediabox.choose(args,self.apps),['plex'])
        args.client = 'sabnzbd'
        with self.assertRaises(ValueError):
            mediabox.choose(args,self.apps)
        args.items = ['jellyfin']
        with self.assertRaises(ValueError):
            mediabox.choose(args,self.apps)
