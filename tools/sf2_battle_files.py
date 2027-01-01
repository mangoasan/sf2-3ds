#!/usr/bin/env python3
"""The fights of the tests and their locations as files of the port, from the headers of the generators (sf2_fight_battles_assets.py and
the ones it runs). The fights of the game come from tools/sf2_act_files.py.

battle/<id>.sf2 (BTTL): BattleSpec of fighter/source/battle_data.h with everything it points to.
location/<name>.sf2 (LOCA): SceneSpec; its pictures are location/<name>_<n>.rgba8. A location is there once for all of its battles.
battles.sf2 (TREE): the list: id, zone, battle, fight. A new battle needs new files, not a new program.
"""
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_battles as B
import sf2_data_files as D
import sf2_film_assets
import sf2_struct_files as S

VERSION = 1
PERKS = {'SF2_FIGHT_PERK_BEGINNER': 1}
HEADERS = ('panel', 'scene', 'sound', 'fighter')


def attribute_of(where, name):
    """Of the Fight, else of its Battle."""
    _, b, f = B.elements(where)
    return f.get(name) or b.get(name)


def inside(path):
    return path.replace('romfs:/', '')


def scene(tables, name, romfs, done):
    """SceneSpec of a battle; its textures move to the folder of the locations."""
    def moved(row, label):
        target = f'location/{name}_{label}.rgba8'
        if name not in done:
            shutil.copyfile(romfs / inside(row[0]), romfs / target)
        return ['romfs:/' + target, *row[1:]]

    own = tables                                                # the header of this location: what it does not write is not in it
    while 'kSceneLayers' not in own.values:
        own = own.base
    textures = [moved(row, n) for n, row in enumerate(tables['kSceneTextures'])]
    emitters = tables['kSceneEmitterCount']
    leaf = tables['kEmitterTexture'] if emitters else None
    return dict(textures=textures, texture_count=len(textures), parts=tables['kSceneParts'], layers=tables['kSceneLayers'], layer_count=len(tables['kSceneLayers']),
                pictures=tables['kScenePictures'], picture_count=len(tables['kScenePictures']), points=tables['kScenePoints'], movers=tables['kSceneMovers'],
                mover_count=tables['kSceneMoverCount'], strips=tables['kSceneStrips'], emitters=tables['kSceneEmitters'], emitter_count=emitters,
                emitter_texture=[moved(leaf, 'leaf')] if emitters else None, colour=tables['kSceneColour'], width=tables['kSceneWidth'],
                height=tables['kSceneHeight'], floor=tables['kSceneFloor'], centre=tables['kSceneCentre'], sequences=own.values.get('kSceneSequences'),
                sequence_count=own.values.get('kSceneSequenceCount', 0), looks=own.values.get('kSceneEmitterLooks') or
                ([[0, 0, leaf[1], leaf[2], 0]] * emitters if emitters else None), opaque=own.values.get('kSceneOpaque', tables['kSceneLayers'][0][4]))


def write_asset_tables(destination):
    """Compile all generated_*_assets.h tables into one versioned, checksummed romfs/game/assets.sf2 (SF2D ASST v1)."""
    destination = Path(destination)
    romfs, source = destination / 'romfs', destination / 'source'
    (romfs / 'game').mkdir(parents=True, exist_ok=True)
    t = None
    for n in ('bar', 'hud', 'panel', 'style', 'spark', 'scene', 'sound', 'fighter'):
        t = S.Tables((source / f'generated_{n}_assets.h').read_text(), t, PERKS)
    spec = dict(
        bar_texture=[t['kBarFile'], t['kBarWidth'], t['kBarHeight'], t['kBarBytes'], t['kBarCrc']],
        bar_frames=t['kBarFrames'], bar_frame_count=len(t['kBarFrames']),
        hud_texture=[t['kHudFile'], t['kHudWidth'], t['kHudHeight'], t['kHudBytes'], t['kHudCrc']],
        hud_frames=t['kHudFrames'], hud_frame_count=len(t['kHudFrames']),
        timer_texture=t['kTimerTexture'], marks_texture=t['kMarksTexture'], hits_texture=t['kHitsTexture'],
        digits_texture=t['kDigitsTexture'], results_texture=t['kResultsTexture'],
        marks_parts=t['kMarksParts'], marks_part_count=len(t['kMarksParts']),
        hits_parts=t['kHitsParts'], hits_part_count=len(t['kHitsParts']),
        results_parts=t['kResultsParts'], results_part_count=len(t['kResultsParts']),
        timer_glyphs=t['kTimerGlyphs'], timer_glyph_count=t['kTimerGlyphCount'], timer_line_height=t['kTimerLineHeight'],
        number_glyphs=t['kNumberGlyphs'], number_glyph_count=t['kNumberGlyphCount'], number_line_height=t['kNumberLineHeight'],
        name_font=t['kNameFont'], prize_factors=t['kPrizeFactors'], prize_share=t['kPrizeShare'],
        style_texture=t['kStyleTexture'], style_parts=t['kStyleParts'], style_part_count=len(t['kStyleParts']),
        style_rules=t['kStyleRules'], style_prizes=t['kStylePrizes'],
        move_style=t['kMoveStyle'], move_style_count=len(t['kMoveStyle']),
        spark_parts=t['kSparkParts'], spark_part_count=len(t['kSparkParts']),
        spark_clips=t['kSparkClips'], spark_clip_count=len(t['kSparkClips']),
        drop_texture=t['kDropTexture'], drop_scale=t['kDropScale'],
        spark_actions=t['kSparkActions'], spark_action_count=len(t['kSparkActions']),
        arrow_texture=t['kArrowTexture'], arrow_part=t['kArrowPart'], arrow_flashing=t['kArrowFlashing'],
        sound_file=t['kSoundFile'], sound_bytes=t['kSoundBytes'], sound_crc=t['kSoundCrc'], sound_rate=t['kSoundRate'],
        sounds=t['kSounds'], sound_count=t['kSoundCount'], start_sound=t['kStartSound'],
        fighters=t['kFighters'], move_pack=t['kMovePack'], turns=t['kTurns'], hits=t['kHits'], ai_rules=t['kAiRules'],
        loadout_player=t['kLoadoutPlayer'], loadout_opponent=t['kLoadoutOpponent'], loadout_taught=t['kLoadoutTaught'], pad0=0,
    )
    return D.write(romfs / 'game/assets.sf2', 'ASST', VERSION, S.picture('AssetTables', spec))


def prepare(destination, more=()):
    """Reads source/generated_*.h and romfs/fight of the destination. Returns the battles and the portraits they need."""
    destination = Path(destination)
    write_asset_tables(destination)
    romfs, source = destination / 'romfs', destination / 'source'
    for folder in ('location', 'music'):
        (romfs / folder).mkdir(exist_ok=True)
    common = None
    for n in HEADERS:
        common = S.Tables((source / f'generated_{n}_assets.h').read_text(), common, PERKS)
    rows, faces, done, listing = {}, set(), {}, ET.Element('Battles')
    for row in more:                                            # the fights of the game
        ET.SubElement(listing, 'Battle', row)
    songs = {}
    for m in re.finditer(r'^namespace battle_(\w+) \{\n(.*?)^\}$', (source / 'generated_battles.h').read_text(), re.S | re.M):
        where = B.BATTLES[m[1]]
        name = 'test_' + m[1]
        t = S.Tables(m[2], common, PERKS)
        place = attribute_of(where, 'Location')
        data = S.picture('SceneSpec', scene(t, place, romfs, done))
        if done.setdefault(place, data) != data:
            raise RuntimeError(f'{place} differs between its battles')
        D.write(romfs / f'location/{place}.sf2', 'LOCA', VERSION, data)
        track = attribute_of(where, 'Music') or 'menu'
        samples = (romfs / inside(t['kMusicFile'])).read_bytes()
        if songs.setdefault(track, samples) != samples:
            raise RuntimeError(f'{name}: another music under the name {track}')
        mine = ['avatar_hero', B.warrior_value(where, 'Avatar')]
        faces |= set(mine)
        spec = dict(title=' '.join(where), hits=t['kBattleHits'], opponent=t['kBattleOpponent'], location=f'romfs:/location/{place}.sf2',
                    faces=[f'romfs:/ui/face/{f}.sf2' for f in mine], names=['NAME_SHADOW', B.warrior_value(where, 'FirstName')], rewards=t['kRewards'],
                    rules=[t['kRules']], left=t['kArenaLeft'], right=t['kArenaRight'], cheat=t['kBeginnerCheat'], tactic=t['kBattleTactic'],
                    tables=t['kBattleTables'], perks=t['kBattlePerks'], music=f'romfs:/music/{track}.sf2', enemies=1, variants=1, loadout=None, models=[None] * 4, player_rules=None, player_rule_count=0)
        blob = D.write(romfs / f'battle/{name}.sf2', 'BTTL', VERSION, S.picture('BattleSpec', spec))
        ET.SubElement(listing, 'Battle', dict(Id=name, Zone=where[0], Battle=where[1], Fight=where[2], Test='1'))
        rows[name] = dict(where='/'.join(where), location=place, bytes=len(blob), music=track, faces=mine)
    D.write_tree(romfs / 'battles.sf2', listing)
    for track in songs:
        sf2_film_assets.song(romfs / f'music/{track}.sf2', track)
    return rows, faces


# First copies of the files above, named only by the old headers.
REPLACED = ('fight/scene*.rgba8', 'fight/*/scene*.rgba8', 'fight/**/faces.rgba8', 'fight/**/names.rgba8', 'fight/**/music.pcm', 'fight/**/leaf.rgba8')


def replaced(romfs):
    return sorted({p for pattern in REPLACED for p in Path(romfs).glob(pattern)})


if __name__ == '__main__':
    import sys
    print(prepare(sys.argv[1]))
