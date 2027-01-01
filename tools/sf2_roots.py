"""Where a file of the game lies: the program first, then the packs of the zones, which the original mounts into the same tree."""
import re

from sf2_recovery import INPUT

# The zones whose fights are in the game, in their order. This is the only place: the packs of Moves (sf2_packs.py), the ratings
# (sf2_difficulty_assets.py), the quests and stages (sf2_game_files.py) and the pictures (sf2_app_assets.py) all ask here.
# The next act is switched on by its name behind the others; EVERY must have it as well.
PLAYED = ('ZONE_1', 'ZONE_2', 'ZONE_3', 'ZONE_4', 'ZONE_5', 'ZONE_6', 'ZONE_7')
EVERY = ('ZONE_1', 'ZONE_2', 'ZONE_3', 'ZONE_4', 'ZONE_5', 'ZONE_6', 'ZONE_7')


def shown(played=PLAYED):
    """The zones that have a map and quests: those that are played and the next one, where the story of the last act leads."""
    behind = EVERY.index(played[-1]) + 1
    return (*played, *EVERY[behind:behind + 1])


def labels(zones=PLAYED):
    """The PackLabels of the things these zones bring: the interlude (*_INTERMISSION of the zones 1-6) is told and sold behind the gates of ZONE_6, the
    seventh act has three packs."""
    more = {'ZONE_6': ('ZONE_IM',), 'ZONE_7': ('ZONE_7_2', 'ZONE_7_3')}
    return tuple(label for z in zones for label in (z, *more.get(z, ())))


def number(zone):
    """3 of ZONE_3."""
    return int(re.fullmatch(r'ZONE_(\d)', zone).group(1))


ZONES = tuple(sorted(p for p in (INPUT / 'unpacked').glob('ZONE_*') if p.is_dir()))
ROOTS = (INPUT, *ZONES)
PICTURES = tuple(z / 'assets/768' for z in ZONES)           # of the packs


def found(name):
    """assets/... in the first place that has it; the path in the program when nobody has, so that an error names it."""
    return next((root / name for root in ROOTS if (root / name).is_file()), INPUT / name)


def picture(name):
    return found(f'assets/768/{name}')


def pictures(folder, pattern='*.png'):
    """{stem: path} of a folder of assets/768 in every place; the first one wins."""
    out = {}
    for root in ROOTS:
        for path in sorted((root / 'assets/768' / folder).glob(pattern)):
            out.setdefault(path.stem, path)
    return out
