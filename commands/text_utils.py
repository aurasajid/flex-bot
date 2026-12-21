"""
text_utils.py - Shared text normalization utilities

Import this in any module that needs to strip Unicode formatting characters
back to plain ASCII/Latin text before regex matching or display.
"""

# ---------------------------------------------------------------------------
# Full Unicode → ASCII translation table
# Covers every common "styled" math/letter-like block used by Telegram
# formatting tools (bold, italic, monospace, small-caps, etc.)
# ---------------------------------------------------------------------------

# Each tuple is  (unicode_chars_string, normal_chars_string)
# Characters are listed in codepoint order so str.maketrans works correctly.
_MAPPING_PAIRS = [

    # ── Monospace ────────────────────────────────────────────────────────────
    ('𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿',                     '0123456789'),
    ('𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Bold ─────────────────────────────────────────────────────────────────
    ('𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗',                     '0123456789'),
    ('𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Italic ───────────────────────────────────────────────────────────────
    ('𝐴𝐵𝐶𝐷𝐸𝐹𝐺𝐻𝐼𝐽𝐾𝐿𝑀𝑁𝑂𝑃𝑄𝑅𝑆𝑇𝑈𝑉𝑊𝑋𝑌𝑍', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝑎𝑏𝑐𝑑𝑒𝑓𝑔ℎ𝑖𝑗𝑘𝑙𝑚𝑛𝑜𝑝𝑞𝑟𝑠𝑡𝑢𝑣𝑤𝑥𝑦𝑧', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Bold Italic ───────────────────────────────────────────────────────────
    ('𝑨𝑩𝑪𝑫𝑬𝑭𝑮𝑯𝑰𝑱𝑲𝑳𝑴𝑵𝑶𝑷𝑸𝑹𝑺𝑻𝑼𝑽𝑾𝑿𝒀𝒁', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝒂𝒃𝒄𝒅𝒆𝒇𝒈𝒉𝒊𝒋𝒌𝒍𝒎𝒏𝒐𝒑𝒒𝒓𝒔𝒕𝒖𝒗𝒘𝒙𝒚𝒛', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Script / Cursive ─────────────────────────────────────────────────────
    ('𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝒶𝒷𝒸𝒹ℯ𝒻ℊ𝒽𝒾𝒿𝓀𝓁𝓂𝓃ℴ𝓅𝓆𝓇𝓈𝓉𝓊𝓋𝓌𝓍𝓎𝓏', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Bold Script ───────────────────────────────────────────────────────────
    ('𝓐𝓑𝓒𝓓𝓔𝓕𝓖𝓗𝓘𝓙𝓚𝓛𝓜𝓝𝓞𝓟𝓠𝓡𝓢𝓣𝓤𝓥𝓦𝓧𝓨𝓩', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝓪𝓫𝓬𝓭𝓮𝓯𝓰𝓱𝓲𝓳𝓴𝓵𝓶𝓷𝓸𝓹𝓺𝓻𝓼𝓽𝓾𝓿𝔀𝔁𝔂𝔃', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Fraktur / Gothic ─────────────────────────────────────────────────────
    ('𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Bold Fraktur ──────────────────────────────────────────────────────────
    ('𝕬𝕭𝕮𝕯𝕰𝕱𝕲𝕳𝕴𝕵𝕶𝕷𝕸𝕹𝕺𝕻𝕼𝕽𝕾𝕿𝖀𝖁𝖂𝖃𝖄𝖅', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝖆𝖇𝖈𝖉𝖊𝖋𝖌𝖍𝖎𝖏𝖐𝖑𝖒𝖓𝖔𝖕𝖖𝖗𝖘𝖙𝖚𝖛𝖜𝖝𝖞𝖟', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Double-struck ─────────────────────────────────────────────────────────
    ('𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡',                     '0123456789'),
    ('𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝕒𝕓𝕔𝕕𝕖𝕗𝕘𝕙𝕚𝕛𝕜𝕝𝕞𝕟𝕠𝕡𝕢𝕣𝕤𝕥𝕦𝕧𝕨𝕩𝕪𝕫', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Sans-serif ────────────────────────────────────────────────────────────
    ('𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫',                     '0123456789'),
    ('𝖠𝖡𝖢𝖣𝖤𝖥𝖦𝖧𝖨𝖩𝖪𝖫𝖬𝖭𝖮𝖯𝖰𝖱𝖲𝖳𝖴𝖵𝖶𝖷𝖸𝖹', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝖺𝖻𝖼𝖽𝖾𝖿𝗀𝗁𝗂𝗃𝗄𝗅𝗆𝗇𝗈𝗉𝗊𝗋𝗌𝗍𝗎𝗏𝗐𝗑𝗒𝗓', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Sans-serif Bold ───────────────────────────────────────────────────────
    ('𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵',                     '0123456789'),
    ('𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞𝗟𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Sans-serif Italic ─────────────────────────────────────────────────────
    ('𝘈𝘉𝘊𝘋𝘌𝘍𝘎𝘏𝘐𝘑𝘒𝘓𝘔𝘕𝘖𝘗𝘘𝘙𝘚𝘛𝘜𝘝𝘞𝘟𝘠𝘡', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝘢𝘣𝘤𝘥𝘦𝘧𝘨𝘩𝘪𝘫𝘬𝘭𝘮𝘯𝘰𝘱𝘲𝘳𝘴𝘵𝘶𝘷𝘸𝘹𝘺𝘻', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Sans-serif Bold Italic ────────────────────────────────────────────────
    ('𝘼𝘽𝘾𝘿𝙀𝙁𝙂𝙃𝙄𝙅𝙆𝙇𝙈𝙉𝙊𝙋𝙌𝙍𝙎𝙏𝙐𝙑𝙒𝙓𝙔𝙕', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('𝙖𝙗𝙘𝙙𝙚𝙛𝙜𝙝𝙞𝙟𝙠𝙡𝙢𝙣𝙤𝙥𝙦𝙧𝙨𝙩𝙪𝙫𝙬𝙭𝙮𝙯', 'abcdefghijklmnopqrstuvwxyz'),

    # ── Small Caps (used by many Telegram bots / formatters) ──────────────────
    # These live in the Phonetic Extensions / Modifier Letters blocks
    ('ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),

    # ── Circled / Enclosed letters ────────────────────────────────────────────
    ('ⒶⒷⒸⒹⒺⒻⒼⒽⒾⒿⓀⓁⓂⓃⓄⓅⓆⓇⓈⓉⓊⓋⓌⓍⓎⓏ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('ⓐⓑⓒⓓⓔⓕⓖⓗⓘⓙⓚⓛⓜⓝⓞⓟⓠⓡⓢⓣⓤⓥⓦⓧⓨⓩ', 'abcdefghijklmnopqrstuvwxyz'),
    ('⓪①②③④⑤⑥⑦⑧⑨',                     '0123456789'),

    # ── Fullwidth ─────────────────────────────────────────────────────────────
    ('ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
    ('ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ', 'abcdefghijklmnopqrstuvwxyz'),
    ('０１２３４５６７８９',                 '0123456789'),
]


def _build_table():
    src, dst = [], []
    for s, d in _MAPPING_PAIRS:
        # Guard: skip pair if lengths differ (avoids silent bugs)
        if len(s) != len(d):
            continue
        src.append(s)
        dst.append(d)
    return str.maketrans(''.join(src), ''.join(dst))


_TABLE = _build_table()


def normalize_text(text: str) -> str:
    """
    Convert any Unicode "styled" characters (monospace, bold math, small-caps,
    double-struck, fraktur, sans-serif, fullwidth, circled, …) back to plain
    ASCII/Latin equivalents.

    Also collapses runs of whitespace within each token so that codes like
      "BDMB-L-S-12345678     1234-5678-9012-3456"
    become
      "BDMB-L-S-12345678 1234-5678-9012-3456"
    which is what the regex patterns expect.

    Args:
        text: Raw text that may contain styled Unicode characters.

    Returns:
        Plain text with all recognised styled characters replaced.
    """
    if not text:
        return text

    # 1. Translate styled Unicode → plain characters
    plain = text.translate(_TABLE)

    # 2. Normalise intra-line whitespace (tabs → spaces, collapse multiples)
    lines = plain.split('\n')
    normalised_lines = [' '.join(line.split()) for line in lines]

    return '\n'.join(normalised_lines)


# Backwards-compatible alias used by repeat_normal.py
convert_unicode_monospace_to_normal = normalize_text
