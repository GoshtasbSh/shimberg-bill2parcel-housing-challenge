# Builds app/src/kit/fonts/inter-arrow-wght-normal.woff2: the U+2192 (rightwards
# arrow) glyph of Inter 4.001, wght axis kept and opsz pinned at 14 like the
# @fontsource-variable/inter wght files (decision D1), names unchanged so CDP
# reports one "Inter" platform font. Session F3 (run 10, lead ruling "F3 lead
# rulings": U+2192 added to the Inter subset, additive) made it. Run once with
# fontTools 4.x:
#   python3 -I app/scripts/inter-arrow-subset.py <Inter[opsz,wght].ttf> \
#       app/src/kit/fonts/inter-arrow-wght-normal.woff2
# Source, sha256 and licence: app/src/kit/fonts/SOURCE.json and OFL.txt.
import sys

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

src, out = sys.argv[1], sys.argv[2]
# Subset first, then pin opsz (fontTools 4.25 subsetting after the
# instancer fails on glyphs with no gvar entry).
font = TTFont(src)
opts = subset.Options()
opts.flavor = "woff2"
opts.name_IDs = ["*"]
opts.name_languages = ["*"]
opts.layout_features = ["*"]
opts.notdef_outline = True
sub = subset.Subsetter(opts)
sub.populate(unicodes=[0x2192])
sub.subset(font)
font = instancer.instantiateVariableFont(font, {"opsz": 14})
font.flavor = "woff2"
font.save(out)
axes = [(a.axisTag, a.minValue, a.maxValue) for a in font["fvar"].axes]
print(out, sorted(font.getBestCmap()), axes)
