"""Read the reviewed Phoenix YAML datasets and their ordered module patches."""
import copy
from pathlib import PurePosixPath

import yaml


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise RuntimeError('Source review required for duplicate YAML key: ' + str(key))
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read(source, path):
    try:
        value = yaml.load(source.read(path), Loader=UniqueLoader)
    except yaml.YAMLError as error:
        raise RuntimeError('Source review required for YAML: ' + path) from error
    if not isinstance(value, dict):
        raise RuntimeError('Source review required for YAML document: ' + path)
    return value


def merge(value, patch):
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    result = copy.deepcopy(value) if isinstance(value, dict) else {}
    for key, replacement in patch.items():
        if replacement is None:
            result.pop(key, None)
        else:
            result[key] = merge(result.get(key), replacement)
    return result


def dataset(source, name):
    value = read(source, 'data/' + name + '.yaml')
    paths = set(source.git('ls-tree', '-r', '--name-only', source.ref, '--', 'modules').splitlines())
    seen = set()
    # Mirrors getDataModulePaths: explicit data roots, otherwise each module's data folder.
    for line in source.read('modules/init.txt').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        entry = PurePosixPath(line)
        root = entry if 'data' in entry.parts else PurePosixPath(entry.parts[0], 'data')
        path = str(PurePosixPath('modules', root, name + '.yaml'))
        if path in seen:
            continue
        seen.add(path)
        if path in paths:
            value = merge(value, read(source, path))
    rows = value.get(name)
    if not isinstance(rows, dict) or not rows:
        raise RuntimeError('Source review required for YAML dataset: ' + name)
    return rows


def weapon_skills(source):
    rows = dataset(source, 'weapon_skills')
    ids = set()
    for name, row in rows.items():
        if not isinstance(name, str) or not isinstance(row, dict):
            raise RuntimeError('Source review required for weapon skill row.')
        for field, minimum in (('id', 1), ('animation', 0)):
            if type(row.get(field)) is not int or not minimum <= row[field] <= 255:
                raise RuntimeError('Source review required for weapon skill ' + field + ': ' + name)
        if row['id'] in ids:
            raise RuntimeError('Source review required for duplicate weapon skill ID: ' + str(row['id']))
        ids.add(row['id'])
    return rows


def job_traits(source):
    """Decode job/rank records like the traits dataset loader, before content filtering."""
    traits = dataset(source, 'traits')
    jobs = read(source, 'data/enums/job.yaml')['values']
    mods = read(source, 'data/enums/mod.yaml')['values']
    content = read(source, 'data/enums/content.yaml')['values']
    records, names = [], {}
    for name, trait in traits.items():
        if (not isinstance(name, str) or not isinstance(trait, dict) or
                set(trait) - {'id', 'merit', 'ranks', 'jobs'} or
                type(trait.get('id')) is not int or not 0 <= trait['id'] < 144):
            raise RuntimeError('Source review required for trait row: ' + str(name))
        if trait['id'] in names:
            raise RuntimeError('Source review required for duplicate trait ID: ' + str(trait['id']))
        names[trait['id']] = name
        merit = trait.get('merit')
        if merit is not None and (not isinstance(merit, str) or not merit):
            raise RuntimeError('Source review required for trait merit: ' + name)
        if merit == 'none':
            merit = None
        ranks = trait.get('ranks', {})
        trait_jobs = trait.get('jobs', {})
        if not isinstance(ranks, dict) or not isinstance(trait_jobs, dict):
            raise RuntimeError('Source review required for trait ranks or jobs: ' + name)
        resolved_ranks = {}
        for rank, bonuses in ranks.items():
            if (type(rank) is not int or not 0 <= rank <= 255 or not isinstance(bonuses, dict) or
                    any(mod not in mods or type(value) is not int or not -32768 <= value <= 32767
                        for mod, value in bonuses.items())):
                raise RuntimeError('Source review required for trait rank modifiers: ' + name)
            resolved_ranks[rank] = {mods[mod]: value for mod, value in bonuses.items()}
        used_ranks = set()
        for job, job_ranks in trait_jobs.items():
            if job not in jobs or jobs[job] == 0 or not isinstance(job_ranks, dict):
                raise RuntimeError('Source review required for trait job: ' + name)
            for rank, entry in job_ranks.items():
                if (type(rank) is not int or not 0 <= rank <= 255 or
                        ('ranks' in trait and rank not in ranks)):
                    raise RuntimeError('Source review required for trait job rank: ' + name)
                if type(entry) is int:
                    entry = {'level': entry}
                if (not isinstance(entry, dict) or set(entry) - {'level', 'content'} or
                        type(entry.get('level')) is not int or not 1 <= entry['level'] <= 99 or
                        (entry.get('content') is not None and
                         (not isinstance(entry['content'], str) or entry['content'] not in content))):
                    raise RuntimeError('Source review required for trait level or content: ' + name)
                used_ranks.add(rank)
                records.append({'job': jobs[job], 'trait': trait['id'], 'rank': rank,
                                'level': entry['level'], 'content': None if entry.get('content') == 'none' else entry.get('content'), 'merit': merit,
                                'mods': resolved_ranks.get(rank, {})})
        if set(ranks) - used_ranks:
            raise RuntimeError('Source review required for unused trait rank: ' + name)
    return records, names
