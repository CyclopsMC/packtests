#!/usr/bin/env python3
"""Builds minimal packs: one Cyclops mod together with only the mods it declares as required, transitively.

Usage:
  minimal-pack.py list <pom.xml>
    Prints the jar file names of the Cyclops mods in a pack, as fetch.sh names them.
  minimal-pack.py assemble <pack-dir> <jar> <out-dir>
    Copies the given jar from the pack and the jars of its required dependencies into out-dir.
"""
import io
import shutil
import sys
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

POM_NS = {'m': 'http://maven.apache.org/POM/4.0.0'}
PROVIDED_MOD_IDS = {'minecraft', 'neoforge', 'java'}
MODS_TOML_PATHS = ['META-INF/neoforge.mods.toml', 'META-INF/mods.toml']


def list_cyclops_jars(pom_path):
    for dependency in ET.parse(pom_path).getroot().findall('m:dependencies/m:dependency', POM_NS):
        group_id = dependency.findtext('m:groupId', namespaces=POM_NS)
        if not group_id.startswith('org.cyclops.'):
            continue
        name = f"{dependency.findtext('m:artifactId', namespaces=POM_NS)}-{dependency.findtext('m:version', namespaces=POM_NS)}"
        classifier = dependency.findtext('m:classifier', namespaces=POM_NS)
        print(f'{name}-{classifier}.jar' if classifier else f'{name}.jar')


def read_mods_tomls(jar):
    """Yields the parsed mods.toml of a jar and of the jars nested in it."""
    for path in MODS_TOML_PATHS:
        if path in jar.namelist():
            try:
                yield tomllib.loads(jar.read(path).decode('utf-8'))
            except tomllib.TOMLDecodeError as e:
                print(f'::warning::Could not parse {path} in {jar.filename}: {e}', file=sys.stderr)
            break
    for name in jar.namelist():
        if name.startswith('META-INF/jarjar/') and name.endswith('.jar'):
            with zipfile.ZipFile(io.BytesIO(jar.read(name))) as nested:
                yield from read_mods_tomls(nested)


def is_required(dependency):
    if dependency.get('side', 'BOTH').upper() == 'CLIENT':
        return False
    if 'type' in dependency:
        return dependency['type'].lower() == 'required'
    return dependency.get('mandatory', True)


def index_pack(pack_dir):
    """Returns which jar provides each mod id, and the required dependencies of each mod id."""
    providers = {}
    dependencies = {}
    for jar_path in sorted(Path(pack_dir).glob('*.jar')):
        with zipfile.ZipFile(jar_path) as jar:
            for mods_toml in read_mods_tomls(jar):
                for mod in mods_toml.get('mods', []):
                    providers.setdefault(mod['modId'], jar_path)
                mods_dependencies = mods_toml.get('dependencies', {})
                if not isinstance(mods_dependencies, dict):
                    # FML only reads dependencies.<modId>, so it ignores a plain [[dependencies]] list.
                    continue
                for mod_id, mod_dependencies in mods_dependencies.items():
                    dependencies.setdefault(mod_id, set()).update(
                        d['modId'] for d in mod_dependencies if 'modId' in d and is_required(d))
    return providers, dependencies


def assemble(pack_dir, jar_name, out_dir):
    providers, dependencies = index_pack(pack_dir)
    root = Path(pack_dir) / jar_name
    jars = {root}
    queue = [mod_id for mod_id, jar in providers.items() if jar == root]
    seen = set(queue)
    while queue:
        for dependency in sorted(dependencies.get(queue.pop(), ())):
            if dependency in seen or dependency in PROVIDED_MOD_IDS:
                continue
            seen.add(dependency)
            if dependency not in providers:
                sys.exit(f'Required dependency {dependency} of {jar_name} is not in {pack_dir}')
            jars.add(providers[dependency])
            queue.append(dependency)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    for jar in sorted(jars):
        shutil.copy(jar, out_dir)
        print(jar.name)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'list':
        list_cyclops_jars(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'assemble':
        assemble(*sys.argv[2:])
    else:
        sys.exit(__doc__)
