"""Job trait exports follow Phoenix's YAML ranks, era gates and loaded patches."""
import copy
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_modifiers as modifiers
import source_parity
import source_yaml


class Source:
    ref = 'reviewed'

    def __init__(self, traits, modules=''):
        self.files = {
            'modules/init.txt': modules,
            'data/traits.yaml': traits,
            'data/enums/job.yaml': 'values: {none: 0, whm: 3, blm: 4, drk: 8, sam: 12}',
            'data/enums/mod.yaml': 'values: {none: 0, mpheal: 71, storetp: 73, clear_mind: 295, desperate_blows: 906}',
            'data/enums/content.yaml': 'values: {none: 0, toau: 3, wotg: 4, abyssea: 8, soa: 9}',
        }

    def read(self, path):
        return self.files[path]

    def git(self, *args):
        return '\n'.join(sorted(self.files))


class TraitRowsTests(unittest.TestCase):
    def test_shorthand_levels_multi_mod_ranks_and_names(self):
        source = Source('''traits:
  clear_mind:
    id: 24
    ranks: {1: {mpheal: 3}, 3: {mpheal: 9, clear_mind: 1}}
    jobs: {whm: {1: 20, 3: {level: 50, content: toau}}}
  auto_refresh: {id: 10}
''')
        rows, names = source_yaml.job_traits(source)
        self.assertEqual(names, {24: 'clear_mind', 10: 'auto_refresh'})
        self.assertEqual(rows, [
            {'job': 3, 'trait': 24, 'rank': 1, 'level': 20, 'content': None, 'merit': None, 'mods': {71: 3}},
            {'job': 3, 'trait': 24, 'rank': 3, 'level': 50, 'content': 'toau', 'merit': None, 'mods': {71: 9, 295: 1}},
        ])

    def test_only_explicitly_loaded_nested_trait_patch_applies(self):
        source = Source('''traits:
  desperate_blows:
    id: 80
    ranks: {1: {desperate_blows: 500}}
    jobs: {drk: {1: {level: 15, content: toau}}}
''', 'era/data\nera/sql/soa\n')
        source.files['modules/era/data/soa/traits.yaml'] = '''traits:
  desperate_blows:
    merit: desperate_blows
    ranks: {1: {desperate_blows: 0}}
    jobs: {drk: {1: {level: 75}}}
'''
        rows, _ = source_yaml.job_traits(source)
        self.assertEqual((rows[0]['level'], rows[0]['mods'], rows[0]['merit']), (15, {906: 500}, None))
        source.files['modules/init.txt'] += 'era/data/soa\n'
        rows, _ = source_yaml.job_traits(source)
        self.assertEqual((rows[0]['level'], rows[0]['mods'], rows[0]['merit']), (75, {906: 0}, 'desperate_blows'))

    def test_unknown_or_malformed_trait_input_requires_review(self):
        base = {'id': 14, 'ranks': {1: {'storetp': 10}}, 'jobs': {'sam': {1: 10}}}
        cases = []
        for key, value in (('id', True), ('id', 144), ('jobs', {'none': {1: 10}}),
                           ('jobs', {'unknown': {1: 10}}), ('jobs', {'sam': {1: 0}}),
                           ('jobs', {'sam': {1: 100}}), ('jobs', {'sam': {1: True}}),
                           ('jobs', {'sam': {1: {'level': 10, 'content': 'unknown'}}}),
                           ('jobs', {'sam': {1: {'level': 10, 'content': ['toau']}}}),
                           ('jobs', {'sam': {2: 10}}), ('ranks', {1: {'unknown': 10}}),
                           ('ranks', {}),
                           ('ranks', {1: {'storetp': 32768}}), ('ranks', {1: {'storetp': True}}),
                           ('ranks', {1: {'storetp': 10}, 2: {'storetp': 15}})):
            value_row = copy.deepcopy(base)
            value_row[key] = value
            cases.append(value_row)
        for row in cases:
            with self.subTest(row=row), self.assertRaisesRegex(RuntimeError, 'Source review required'):
                source_yaml.job_traits(Source('traits: ' + repr({'store_tp': row})))
        with self.assertRaisesRegex(RuntimeError, 'duplicate trait ID'):
            source_yaml.job_traits(Source('traits: {store_tp: {id: 14}, other: {id: 14}}'))

    def test_explicit_none_content_and_merit_have_no_gate(self):
        rows, _ = source_yaml.job_traits(Source('''traits:
  store_tp:
    id: 14
    merit: none
    ranks: {1: {storetp: 10}}
    jobs: {sam: {1: {level: 10, content: none}}}
'''))
        self.assertEqual(modifiers.eligible_traits(rows), [
            {'job': 12, 'trait': 14, 'rank': 1, 'level': 10, 'mods': {73: 10}},
        ])

    def test_profile_filters_modern_and_post_75_ranks(self):
        rows = [
            {'job': 12, 'trait': 14, 'rank': 1, 'level': 10, 'content': None, 'merit': None, 'mods': {73: 10}},
            {'job': 12, 'trait': 14, 'rank': 2, 'level': 30, 'content': 'wotg', 'merit': None, 'mods': {73: 15}},
            {'job': 12, 'trait': 14, 'rank': 3, 'level': 80, 'content': 'toau', 'merit': None, 'mods': {73: 20}},
            {'job': 3, 'trait': 24, 'rank': 1, 'level': 20, 'content': 'toau', 'merit': None, 'mods': {71: 3, 999: 4}},
        ]
        self.assertEqual(modifiers.eligible_traits(rows), [
            {'job': 3, 'trait': 24, 'rank': 1, 'level': 20, 'mods': {71: 3}},
            {'job': 12, 'trait': 14, 'rank': 1, 'level': 10, 'mods': {73: 10}},
        ])

    def test_unmodeled_nonzero_merit_bonus_requires_review(self):
        row = {'job': 8, 'trait': 80, 'rank': 1, 'level': 75, 'content': 'toau',
               'merit': 'desperate_blows', 'mods': {906: 500}}
        with self.assertRaisesRegex(RuntimeError, 'merit-gated trait'):
            modifiers.eligible_traits([row])
        row['mods'][906] = 0
        self.assertEqual(modifiers.eligible_traits([row])[0]['mods'], {906: 0})


REPOSITORY = Path(os.environ.get('CADENCE_SOURCE_REPO', source_parity.ROOT.parent / 'Phoenix'))


@unittest.skipUnless((REPOSITORY / '.git').exists(), 'Set CADENCE_SOURCE_REPO to the reviewed Phoenix repository')
class ReviewedTraitsTests(unittest.TestCase):
    def test_real_source_ranks_keep_resting_and_attack_bonuses(self):
        source = modifiers.DataSource(REPOSITORY, modifiers.REF)
        rows, names = source_yaml.job_traits(source)
        traits = {(row['job'], row['trait'], row['rank']): row for row in modifiers.eligible_traits(rows)}
        self.assertEqual(traits[3, 24, 3]['mods'], {71: 9, 295: 1})
        self.assertEqual(traits[4, 24, 5]['mods'], {71: 15, 295: 2})
        self.assertEqual(traits[12, 14, 4]['mods'], {73: 25})
        self.assertEqual(traits[2, 23, 6]['mods'], {173: 180})
        self.assertEqual(traits[13, 18, 4]['mods'], {259: 30})
        self.assertEqual(names[14], 'store_tp')
        self.assertTrue(all(row['level'] <= 75 and row['job'] <= 18 for row in traits.values()))
        # The currently loaded profile has no era/data/soa trait patch.
        self.assertEqual((traits[8, 80, 1]['level'], traits[8, 80, 1]['mods']), (15, {906: 500}))


if __name__ == '__main__':
    unittest.main()
