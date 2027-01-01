#pragma once
#include <3ds/services/cfgu.h>
#include <cstring>

/* All 12 languages present in assets/localizations of SF2 1.9.38:
 * eng, rus, fra, ger, ita, spa, por, tur, jpn, kor, chn, chn_tr.
 * Arabic (arb) is commented out in localization.xml and has no text or font files in 1.9.38.
 *
 * Original game strings come strictly from <lang>_words.sf2; this header only holds:
 * 1) Per-language font metrics, icons, splashes and logos copied from localization.xml;
 * 2) Port-only UI labels (settings extensions, cheat menu, error notices, shop section captions). */

struct PortLanguage {
    const char *code;
    const char *font_pack;          /* "eng" for Latin languages, "rus" for Russian, own code for CJK/Korean */
    const char *icon;               /* batchSettings.plist flag icon */
    const char *title_file;         /* startLoading*.jpg -> romfs:/ui/title*.sf2 */
    const char *between_file;       /* loading.jpg + logo*.png -> romfs:/ui/between*.sf2 */
    float scale;                    /* localization.xml Font Name="sakkal" Scale */
    float shift_y;                  /* localization.xml ShiftY */
    float shift_x;                  /* localization.xml ShiftX */
    bool has_cuts;                  /* pre-cut bitmap sizes match this language's Scale */
    bool cjk_single_sheet;          /* single 1024x1024 A8 sheet shared by text and title (Old 3DS RAM) */
    bool china_style;               /* localization.xml ChinaStyle="1" */
    bool space_group;               /* thousands separator: ' ' vs ',' */
};

inline constexpr unsigned kPortLanguageCount = 12;

inline constexpr PortLanguage kPortLanguages[kPortLanguageCount] = {
    {"eng",    "eng",    "usbr", "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     1.00f, -5.0f, 0.0f, true,  false, false, false},
    {"rus",    "rus",    "rus",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.67f,  0.0f, 0.0f, true,  false, false, true},
    {"fra",    "eng",    "fra",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.93f, -5.0f, 0.0f, true,  false, false, true},
    {"ger",    "eng",    "ger",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.95f, -5.0f, 0.0f, true,  false, false, true},
    {"ita",    "eng",    "ita",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.93f, -5.0f, 0.0f, true,  false, false, false},
    {"spa",    "eng",    "spa",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.90f, -5.0f, 0.0f, true,  false, false, false},
    {"por",    "eng",    "ptbr", "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     0.90f, -5.0f, 0.0f, true,  false, false, true},
    {"tur",    "eng",    "tur",  "romfs:/ui/title.sf2",     "romfs:/ui/between.sf2",     1.00f, -5.0f, 0.0f, true,  false, false, false},
    {"jpn",    "jpn",    "jpn",  "romfs:/ui/title_jpn.sf2", "romfs:/ui/between_jpn.sf2", 0.76f,  2.0f, 0.0f, false, true,  true,  false},
    {"kor",    "kor",    "kor",  "romfs:/ui/title_kor.sf2", "romfs:/ui/between_kor.sf2", 0.72f,  0.0f, 8.0f, false, true,  false, false},
    {"chn",    "chn",    "chn",  "romfs:/ui/title_chn.sf2", "romfs:/ui/between_chn.sf2", 0.76f,  2.0f, 0.0f, false, true,  true,  false},
    {"chn_tr", "chn_tr", "chn",  "romfs:/ui/title_chn.sf2", "romfs:/ui/between_chn.sf2", 0.70f,  2.0f, 0.0f, false, true,  true,  false},
};

inline unsigned port_language_index(const char *code) {
    if (code && *code) {
        for (unsigned i = 0; i < kPortLanguageCount; ++i)
            if (!std::strcmp(kPortLanguages[i].code, code)) return i;
    }
    return 0u;
}

inline const PortLanguage &port_language(const char *code) {
    return kPortLanguages[port_language_index(code)];
}

inline const char *port_system_language(u8 system_language) {
    switch (system_language) {
    case CFG_LANGUAGE_JP: return "jpn";
    case CFG_LANGUAGE_EN: return "eng";
    case CFG_LANGUAGE_FR: return "fra";
    case CFG_LANGUAGE_DE: return "ger";
    case CFG_LANGUAGE_IT: return "ita";
    case CFG_LANGUAGE_ES: return "spa";
    case CFG_LANGUAGE_ZH: return "chn";
    case CFG_LANGUAGE_KO: return "kor";
    case CFG_LANGUAGE_PT: return "por";
    case CFG_LANGUAGE_RU: return "rus";
    case CFG_LANGUAGE_TW: return "chn_tr";
    default: return "eng";
    }
}

enum class PortText : unsigned {
    kCheats,
    kControls,
    kCtrlBattle,
    kCtrlMenus,
    kCtrlMove,
    kCtrlPunch,
    kCtrlKick,
    kCtrlMagic,
    kCtrlRanged,
    kCtrlPause,
    kCtrlTabs,
    kCtrlNav,
    kCtrlConfirm,
    kCtrlBack,
    kCtrlEquip,
    kCtrlRubies,
    kCtrlMenuRoll,
    kNewGame,
    kConfirmReset,
    kOn,
    kOff,
    kGiveCoins,
    kGiveRubies,
    kGreenEnergy,
    kRedEnergy,
    kPurpleEnergy,
    kPlusLevel,
    kImmortal,
    kWeakEnemy,
    kLevelUp,
    kLastLevel,
    kTabWeapon,
    kTabArmor,
    kTabHelm,
    kTabRanged,
    kTabMagic,
    kCannotShow,
    kError,
    kLogNotice,
    kNoMemory,
    kNotReady,
    kCount
};

inline const char *port_text(const char *code, PortText id) {
    static constexpr const char *kTable[kPortLanguageCount][static_cast<unsigned>(PortText::kCount)] = {
        /* eng */ {
            "Cheats", "Controls", "Battle", "Menu",
            "Move", "Punch", "Kick", "Magic", "Ranged", "Pause",
            "Tabs", "Select", "Confirm", "Back", "Equip / Try", "Rubies", "Menu",
            "New game", "Sure? All is lost!", "ON", "OFF",
            "Give coins", "Give rubies", "Green energy", "Red energy", "Purple energy",
            "+1 level", "Immortal", "Weak enemy (1% HP)", "Level up!", "Max level reached",
            "Weapon", "Armor", "Helm", "Ranged", "Magic",
            "This cannot be shown yet", "Error",
            "The game goes on, see 3ds/sf2/log.txt.", "Not enough memory for this fight.", "This fight is not on the 3DS yet."
        },
        /* rus */ {
            "Читы", "Управление", "Бой", "Меню",
            "Движение", "Удар рукой", "Удар ногой", "Магия", "Дальнее", "Пауза",
            "Вкладки", "Выбор", "Подтвердить", "Назад", "Надеть / Примерить", "Рубины", "Меню",
            "Новая игра", "Точно? Всё пропадёт!", "ВКЛ", "ВЫКЛ",
            "Выдать монеты", "Выдать рубины", "Зелёная энергия", "Красная энергия", "Фиолет. энергия",
            "+1 уровень", "Бессмертие", "Слабый враг (1% HP)", "Новый уровень!", "Уровень уже последний",
            "Оружие", "Броня", "Шлем", "Дальнее", "Магия",
            "Эту вещь пока нельзя показать", "Ошибка",
            "Игра продолжается, запись в 3ds/sf2/log.txt.", "Для этого боя не хватило памяти.", "Этот бой ещё не перенесён на 3DS."
        },
        /* fra */ {
            "Triches", "Commandes", "Combat", "Menu",
            "Bouger", "Poing", "Pied", "Magie", "Distance", "Pause",
            "Onglets", "Choisir", "Valider", "Retour", "Équiper / Essayer", "Gemmes", "Menu",
            "Nouvelle partie", "Sûr ? Tout sera perdu !", "OUI", "NON",
            "Donner pièces", "Donner gemmes", "Énergie verte", "Énergie rouge", "Énergie violette",
            "+1 niveau", "Immortel", "Ennemi faible (1% PV)", "Niveau supérieur !", "Niveau max atteint",
            "Arme", "Armure", "Casque", "Distance", "Magie",
            "Aperçu indisponible", "Erreur",
            "Le jeu continue, voir 3ds/sf2/log.txt.", "Mémoire insuffisante pour ce combat.", "Ce combat n'est pas encore sur 3DS."
        },
        /* ger */ {
            "Cheats", "Steuerung", "Kampf", "Menü",
            "Bewegen", "Schlag", "Tritt", "Magie", "Fernkampf", "Pause",
            "Reiter", "Auswahl", "OK", "Zurück", "Ausrüsten / Test", "Rubine", "Menü",
            "Neues Spiel", "Sicher? Alles geht verloren!", "EIN", "AUS",
            "Münzen geben", "Rubine geben", "Grüne Energie", "Rote Energie", "Lila Energie",
            "+1 Stufe", "Unsterblich", "Schwacher Gegner (1%)", "Stufenaufstieg!", "Max. Stufe erreicht",
            "Waffe", "Rüstung", "Helm", "Fernkampf", "Magie",
            "Vorschau nicht verfügbar", "Fehler",
            "Spiel läuft weiter, siehe 3ds/sf2/log.txt.", "Nicht genug Speicher für diesen Kampf.", "Dieser Kampf ist noch nicht auf 3DS."
        },
        /* ita */ {
            "Trucchi", "Comandi", "Lotta", "Menu",
            "Muovi", "Pugno", "Calcio", "Magia", "Distanza", "Pausa",
            "Schede", "Scegli", "Conferma", "Indietro", "Equip. / Prova", "Rubini", "Menu",
            "Nuova partita", "Sicuro? Perderai tutto!", "ON", "OFF",
            "Dai monete", "Dai rubini", "Energia verde", "Energia rossa", "Energia viola",
            "+1 livello", "Immortale", "Nemico debole (1% HP)", "Nuovo livello!", "Livello massimo",
            "Arma", "Armatura", "Elmo", "Distanza", "Magia",
            "Anteprima non disponibile", "Errore",
            "Il gioco continua, vedi 3ds/sf2/log.txt.", "Memoria insufficiente per questo scontro.", "Questo scontro non è ancora su 3DS."
        },
        /* spa */ {
            "Trucos", "Controles", "Combate", "Menú",
            "Mover", "Puño", "Patada", "Magia", "Distancia", "Pausa",
            "Pestañas", "Elegir", "Aceptar", "Atrás", "Equipar / Probar", "Gemas", "Menú",
            "Nueva partida", "¿Seguro? ¡Se perderá todo!", "SÍ", "NO",
            "Dar monedas", "Dar gemas", "Energía verde", "Energía roja", "Energía morada",
            "+1 nivel", "Inmortal", "Enemigo débil (1% PV)", "¡Subiste de nivel!", "Nivel máximo",
            "Arma", "Armadura", "Yelmo", "Distancia", "Magia",
            "No se puede mostrar aún", "Error",
            "El juego sigue, ver 3ds/sf2/log.txt.", "No hay memoria para este combate.", "Este combate aún no está en 3DS."
        },
        /* por */ {
            "Trapaças", "Controles", "Batalha", "Menu",
            "Mover", "Soco", "Chute", "Magia", "Distância", "Pausa",
            "Abas", "Escolher", "Confirmar", "Voltar", "Equipar / Provar", "Rubis", "Menu",
            "Novo jogo", "Certeza? Tudo será perdido!", "SIM", "NÃO",
            "Dar moedas", "Dar rubis", "Energia verde", "Energia vermelha", "Energia roxa",
            "+1 nível", "Imortal", "Inimigo fraco (1% HP)", "Subiu de nível!", "Nível máximo",
            "Arma", "Armadura", "Elmo", "Distância", "Magia",
            "Não é possível mostrar", "Erro",
            "O jogo continua, veja 3ds/sf2/log.txt.", "Sem memória para esta luta.", "Esta luta ainda não está no 3DS."
        },
        /* tur */ {
            "Hileler", "Kontroller", "Dövüş", "Menü",
            "Hareket", "Yumruk", "Tekme", "Büyü", "Menzilli", "Duraklat",
            "Sekmeler", "Seç", "Onayla", "Geri", "Kuşan / Dene", "Yakut", "Menü",
            "Yeni oyun", "Emin misin? Her şey silinir!", "AÇIK", "KAPALI",
            "Para ver", "Yakut ver", "Yeşil enerji", "Kırmızı enerji", "Mor enerji",
            "+1 seviye", "Ölümsüz", "Zayıf rakip (1% HP)", "Seviye atladın!", "En son seviye",
            "Silah", "Zırh", "Miğfer", "Menzilli", "Büyü",
            "Bu öğe henüz gösterilemiyor", "Hata",
            "Oyun devam ediyor, bkz. 3ds/sf2/log.txt.", "Bu dövüş için bellek yetersiz.", "Bu dövüş henüz 3DS'te yok."
        },
        /* jpn */ {
            "チート", "操作方法", "バトル", "メニュー",
            "移動", "パンチ", "キック", "魔法", "遠距離", "ポーズ",
            "タブ切替", "選択", "決定", "戻る", "装備 / 試着", "ジェム", "メニュー",
            "ニューゲーム", "本当に初期化しますか？", "ON", "OFF",
            "コイン追加", "ジェム追加", "緑エネルギー", "赤エネルギー", "紫エネルギー",
            "レベル +1", "無敵", "弱い敵 (HP 1%)", "レベルアップ！", "最大レベルです",
            "武器", "防具", "兜", "遠距離", "魔法",
            "まだ表示できません", "エラー",
            "続行します。3ds/sf2/log.txt を確認。", "この戦闘のメモリが不足しています。", "この戦闘はまだ3DS未対応です。"
        },
        /* kor */ {
            "치트", "조작 방법", "전투", "메뉴",
            "이동", "펀치", "킥", "마법", "원거리", "일시정지",
            "탭 전환", "선택", "확인", "뒤로", "장착 / 시착", "보석", "메뉴",
            "새 게임", "정말 초기화할까요?", "켬", "끔",
            "코인 지급", "보석 지급", "초록 에너지", "빨강 에너지", "보라 에너지",
            "레벨 +1", "무적", "약한 적 (HP 1%)", "레벨 업!", "최대 레벨입니다",
            "무기", "갑옷", "투구", "원거리", "마법",
            "아직 표시할 수 없습니다", "오류",
            "계속 진행됩니다. 3ds/sf2/log.txt 확인.", "이 전투에 메모리가 부족합니다.", "이 전투는 아직 3DS 미지원입니다."
        },
        /* chn */ {
            "作弊菜单", "操作说明", "战斗", "菜单",
            "移动", "拳击", "踢击", "魔法", "暗器", "暂停",
            "切换栏目", "选择", "确认", "返回", "装备 / 试穿", "宝石", "菜单",
            "新游戏", "确定？进度将全部清除！", "开", "关",
            "获得金币", "获得宝石", "绿色能量", "红色能量", "紫色能量",
            "等级 +1", "无敌", "虚弱敌人 (1% 血量)", "等级提升！", "已达最高等级",
            "武器", "护甲", "头盔", "暗器", "魔法",
            "暂无法预览此物品", "错误",
            "游戏继续，详情见 3ds/sf2/log.txt。", "内存不足，无法开始此战斗。", "此战斗尚未适配 3DS。"
        },
        /* chn_tr */ {
            "作弊選單", "控制說明", "戰鬥", "選單",
            "移動", "拳擊", "踢擊", "魔法", "暗器", "暫停",
            "切換分頁", "選擇", "確認", "返回", "裝備 / 試穿", "寶石", "選單",
            "新遊戲", "確定？進度將全部清除！", "開", "關",
            "獲得金幣", "獲得寶石", "綠色能量", "紅色能量", "紫色能量",
            "等級 +1", "無敵", "虛弱敵人 (1% 血量)", "等級提升！", "已達最高等級",
            "武器", "護甲", "頭盔", "暗器", "魔法",
            "暫無法預覽此物品", "錯誤",
            "遊戲繼續，詳情見 3ds/sf2/log.txt。", "記憶體不足，無法開始此戰鬥。", "此戰鬥尚未適配 3DS。"
        },
    };
    return kTable[port_language_index(code)][static_cast<unsigned>(id)];
}
