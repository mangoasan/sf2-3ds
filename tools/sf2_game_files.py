#!/usr/bin/env python3
"""Tables of the game between the fights as TREE files: quests, stages, items, progress, the new player.

The original files are not changed. What a single player without a network never meets is left out of the quests here, by the
rules of docs/PORT_RULES.md and docs/QUESTS.md (6): KEPT is the list of the quests of quests.xml that stay, everything else is
written to the record with the reason. The files of a zone are taken whole, except DROPPED.
"""
import copy
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_data_files as D
import sf2_difficulty_assets
import sf2_enchantments
import sf2_fight_triggers
import sf2_roots
from sf2_recovery import INPUT

TABLES = INPUT / 'unpacked/files/assets'
KEPT = '''zone2_ForcedPackDownload zone3_ForcedPackDownload zone4_ForcedPackDownload zone5_ForcedPackDownload zone6_ForcedPackDownload
Intermission_ForcedPackDownload zone7_ForcedPackDownload zone7_2_ForcedPackDownload zone7_3_ForcedPackDownload VariablesReset AttachScripts_Zone1 AttachScripts_Zone2 AttachScripts_Zone3 AttachScripts_Zone4 AttachScripts_Zone5 AttachScripts_Zone6 AttachScripts_intermission AttachScripts_Zone7
ZONE_7_unlock_exception ZONE_7_2_unlock_exception ZONE_7_3_unlock_exception AvatarFinalChange HumanAvatar ScriptsResumeOnStart FirstGuardBeaten SetLevelUpProfileFlag LevelUpFirstTime LevelUp
ShowUpgrades ShowUpgradesSai ShowUpgradesKnives ShowUpgradesOldLeather ShowUpgradesKendoMask LastBattleLost ShopAdviceArmor ShopAdviceWeapon
ShopAdviceHelm DifficultyAlert FindTopItems ChallengeRun ChallengeEnterMainGame ChallengeEnterIntermission ChallengeEnterZone7Chapter2 ChallengeEnterZone7Chapter3 ChallengeEnter
ChallengeDenied1 ChallengeDenied2 ChallengeDenied3 ChallengeDenied4 ChallengeDenied5 TournamentsLeftReminderWrapper ChallengesLeftReminderWrapper
TournamentsLeftReminder ChallengesLeftReminder RangedAvailable MagicAvailable LaunchDuel DuelRun DuelEnter DuelEnterNoDescription NewBestWeapon NewBestArmor NewBestHelm NewBestRanged NewBestMagic
WorseWeaponEquipped WorseArmorEquipped WorseHelmEquipped UpgradeToLevelReminder SurvivalCounter SurvivalCounterReset FinetuneStrangerTriggerLevel
DojoDiscipleGreetings
Locate_EclipseModeOn_Button Locate_EclipseModeOff_Button EclipseMode_ButtonOn EclipseMode_ButtonOff EcpliseModeReplayTutorialOnButtonPress
EcpliseModeToggleBattlesOn EcpliseModeToggleBattlesOff HideNormalModeBattles ShowNormalModeBattles ShowEclipseModeBattles HideEclipseModeBattles
UnlockTournament_EclipseMode_NotInEclipseMode UnlockTournament_EclipseMode_InEclipseMode UnlockChallenge_EclipseMode_NotInEclipseMode
UnlockChallenge_EclipseMode_InEclipseMode UnlockBossFight_EclipseMode_NotInEclipseMode UnlockBossFight_EclipseMode_InEclipseMode
UnlockTournament_EclipseMode_Update UnlockChallenge_EclipseMode_Update UnlockBossFights_EclipseMode_Update UnlockBossFights_EclipseMode_Update_InEclipseMode
EclipseModeTutorial EclipseModeReplayTutorial FindEclipseModeReplayTutorialBattle EclipseModeTutorialPart2
ForgeTutorial FindBestArmor ForgeNotificationSimple RefreshForgeNotificationSimple ForgeNotificationMedium RefreshForgeNotificationMedium
EasyFightsCounter EasyFightsCounterReset EasyFightsCounterResetToEight GoldInEclipseDialog GoldInEclipseNotification
AscensionLauncher AscensionZoneIntro AscensionCheckTickets AscensionEnterNoTickets Asc_current_zone_reset_1 Asc_current_zone_reset_2
SuperEnchantmentActivation SuperEnchantmentDeactivation'''.split()
# The mode of the eclipse (docs/ECLIPSE_PLAN.md): the button of the map, the battles *_ECLIPSEMODE shown and hidden, opened after the
# battles of the story, the lessons. UpdateTo1'9'* and EclipseBattlesChecker
# (by ?DataVersion): moved saves of older versions, a save of the port never needs them.
DROPPED = {'FirstSuperItemAvailable': 'offers an item for real money',
           # The Puppeteer behind the first defeat only sends the player to the raids, which need the network.
           'Zone2LossTutor': 'its words and its button lead to the raids'}
ZONES = ('Punchbag', *sf2_roots.shown())                # the last one has its map and its quests, its fights are not in the port yet
# Actions of kept quests that only talk to the network, a store or the phone.
FOREIGN = ('SendStrangerStats', 'ShowAd', 'OpenUrl', 'SetFBIndicator', 'FacebookAPICall', 'TapjoyActionCall', 'ShowNews', 'RemovePack')


def without(root, tags, gone):
    # <Download Pack=...> keeps only its <Success>: the port has the data of every pack, and the <ToggleItems Label="ZONE_2"> there opens the
    # things of the act in the shop (sf2_quests_packs in engine/src/quest.c).
    for load in root.iter('Download'):
        for child in list(load):
            if child.tag != 'Success':
                load.remove(child)
                gone['Download/' + child.tag] = gone.get('Download/' + child.tag, 0) + 1
    for parent in root.iter():
        for child in list(parent):
            if child.tag in tags:
                parent.remove(child)
                gone[child.tag] = gone.get(child.tag, 0) + 1


def voices():
    """Voice of every Warrior (of his Template, 0x4a26a1a0) by his portrait: a fighter with a portrait has one voice in all of stages.xml."""
    stages = D.load_xml(TABLES / 'stages.xml')
    templates, found, out = {t.get('Name'): t for t in stages.iter('Template')}, {}, ET.Element('Voices')

    def own(e, name):
        while e is not None:
            if e.get(name) is not None:
                return e.get(name)
            e = templates.get(e.get('Template'))
    for w in (*templates.values(), *stages.iter('Warrior')):
        if own(w, 'Avatar'):
            found.setdefault(own(w, 'Avatar').lower(), set()).add(own(w, 'Voice') or '')
    for face, names in sorted(found.items()):
        if len(names) != 1:
            raise RuntimeError(f'{face} has several voices: {names}')
        ET.SubElement(out, 'Face', dict(Name=face, Voice=names.pop()))
    return out


def eclipse_from_the_first(root):
    """Rule of the port (the user, 21 December 2026). In the original the battles of the eclipse take the places of the won ones only behind the
    second lesson (EclipseModeReplayTutorial, after ZONE_2|Tournament|11), and the button is lost when the game is closed before it: until then
    the map of act 1 shows COMPLETED in the eclipse. Here both follow the button from the first lesson on, and a save that was closed in the
    eclipse shows them at once. The second lesson itself and its events stay."""
    quests = {q.get('Name'): q for q in root}
    for name in ('EcpliseModeToggleBattlesOn', 'EcpliseModeToggleBattlesOff', 'Locate_EclipseModeOn_Button', 'Locate_EclipseModeOff_Button'):
        rows = [c for c in quests[name].find('Conditions') if c.get('Value1') == '_EclipseModeReplayTutorial']
        if len(rows) != 1:
            raise RuntimeError(f'{name}: no condition of the second lesson')
        rows[0].set('Value1', '_EclipseModeEnabled')
    ET.SubElement(quests['Locate_EclipseModeOff_Button'].find('Actions'), 'Activate', ActionID='EcpliseModeToggleBattlesOn')


def achievements():
    """Achievements.xml without the numbers of the stores, and <AchievementCounter> of internalSettings.xml (engine/src/achievements.c)."""
    root = ET.Element('AchievementData')
    root.append(copy.deepcopy(D.load_xml(TABLES / 'internalSettings.xml').find('AchievementCounter')))
    root.append(D.load_xml(TABLES / 'Achievements.xml'))
    for a in root.iter('Achievement'):
        for store in ('GameCenterID', 'GooglePlayID'):
            a.attrib.pop(store, None)
    return root


def item_sets():
    """Perk of a set -> its <ItemSet> of list.xml. forge.xml names four of them, list.xml has the things of one (docs/FORGE.md)."""
    ready = {s.get('Name') for s in ET.parse(TABLES / 'list.xml').getroot().iter('ItemSet')}
    return {p.get('Name'): p.get('ItemSet') for p in ET.parse(TABLES / 'perks.xml').getroot().iter('Perk') if p.get('PerkType') == 'Combo' and p.get('ItemSet') in ready}


def forge_file(path):
    """forge.xml; the enchantments of the sets say their set, those of sets without things are left out (docs/FORGE.md)."""
    root, sets = D.load_xml(TABLES / 'forge.xml'), item_sets()
    for v in root.iter('Enchantments'):
        for p in list(v):
            if p.get('Name') in sets:
                p.set('ItemSet', sets[p.get('Name')])
            elif '_SET_' in p.get('Name'):
                v.remove(p)
    return D.write_tree(path, root)


def prepare(destination, zones=ZONES, ratings=True, ahead=False):
    """ahead: with the story of act 7 before its fights are in the build; it begins with a fight of its own (MINIBOSS_SHROUD), so until then it waits
    (AttachScripts_Zone7 takes it up at the first start of a build that has it). ratings=False: without the difficulty of the fights, which the original ARM code computes for minutes (tools/verify-story.py)."""
    out = Path(destination) / 'romfs/game'
    out.mkdir(parents=True, exist_ok=True)
    record, gone = {}, {}
    root = ET.Element('Quests')
    left = []
    for q in D.load_xml(TABLES / 'quests.xml').iter('Quest'):
        (root.append(copy.deepcopy(q)) if q.get('Name') in KEPT else left.append(q.get('Name')))
    missing = set(KEPT) - {q.get('Name') for q in root}
    if missing:
        raise RuntimeError(f'no such quests: {missing}')
    eclipse_from_the_first(root)
    without(root, FOREIGN, gone)
    record['quests'] = dict(kept=len(root), left_out=left, actions_left_out=gone)
    D.write_tree(out / 'quests.sf2', root)
    for zone in (z.lower() for z in zones if z.startswith('ZONE_') and (z != 'ZONE_7' or ahead or z in sf2_roots.PLAYED)):
        for part in ('core', 'story'):
            source = TABLES / f'quest_extensions/{zone}/{part}.xml'
            if not source.exists():
                continue
            tree = D.load_xml(source)
            for q in list(tree):
                if q.get('Name') in DROPPED:
                    tree.remove(q)
            without(tree, FOREIGN, gone)
            D.write_tree(out / f'{zone}_{part}.sf2', tree)
            record[f'{zone}_{part}'] = len(tree)
    if 'ZONE_6' in zones:                                   # behind the last battle of zone 6
        tree = D.load_xml(TABLES / 'quest_extensions/intermission/story.xml')
        without(tree, FOREIGN, gone)
        D.write_tree(out / 'intermission_story.sf2', tree)
        record['intermission_story'] = len(tree)
    stages = D.load_xml(TABLES / 'stages.xml')
    all_zones = stages.find('Zones')
    for z in list(all_zones):
        if z.get('Name') not in zones:
            all_zones.remove(z)
    D.write_tree(out / 'stages.sf2', stages)
    items = D.load_xml(TABLES / 'list.xml')
    D.write_tree(out / 'items.sf2', items)
    D.write_tree(out / 'progress.sf2', D.load_xml(TABLES / 'CharacterProgress.xml'))
    # Scales of the attribute bars and the like: small parts of internalSettings.xml
    settings, kept = D.load_xml(TABLES / 'internalSettings.xml'), ET.Element('Settings')
    for name in ('BarScales',):
        kept.append(next(settings.iter(name)))
    D.write_tree(out / 'settings.sf2', kept)
    D.write_tree(out / 'perks.sf2', sf2_enchantments.pictures())     # name and picture of every Perk, what the shop says of those of the items
    D.write_tree(out / 'fight_perks.sf2', sf2_fight_triggers.definitions((*sf2_fight_triggers.ACT_1, *sf2_fight_triggers.OF_WARRIORS)))      # those that act during a fight: docs/FIGHT_TRIGGERS.md
    shown = ET.Element('Moves')                             # <Profile Show="1"> of moves.xml; the keys come from the pack of the Moves
    for m in D.load_xml(TABLES / 'animations/moves.xml').iter('Move'):
        for p in m.findall('Profile'):
            if p.get('Show') == '1':
                ET.SubElement(shown, 'Move', {k: v for k, v in dict(Name=m.get('Name'), Rank=p.get('Rank', '0'), Icon=p.get('Icon'), Keys=p.get('KeysDescription')).items() if v})
    D.write_tree(out / 'moves.sf2', shown)
    forge_file(out / 'forge.sf2')
    D.write_tree(out / 'voices.sf2', voices())
    D.write_tree(out / 'achievements.sf2', achievements())  # docs/ACHIEVEMENTS.md
    D.write_tree(out / 'user.sf2', D.load_xml(TABLES / 'usersDefault.xml'))
    if ratings:
        record['ratings'] = sf2_difficulty_assets.prepare(destination)  # the difficulty of every fight: docs/DIFFICULTY.md
    record['files'] = {p.name: p.stat().st_size for p in sorted(out.glob('*.sf2'))}
    return record


if __name__ == '__main__':
    r = prepare(sys.argv[1])
    r['quests']['left_out'] = len(r['quests']['left_out'])
    print(json.dumps(r, indent=1))
