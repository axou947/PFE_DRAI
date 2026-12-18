# Fonts of the committee note PDF

Inter 4.0 (Regular, SemiBold, Bold, Italic) by The Inter Project Authors, under the SIL Open Font License 1.1 (OFL.txt).
Subset to Latin-1 plus the typographic signs the note uses (€, −, –, —, ’, “ ”, «», …, ≤, ≥, →, ▲, ▼) with fontTools:

```
pyftsubset Inter-Regular.otf --unicodes="U+0020-007E,U+00A0-00FF,U+0152-0153,U+0178,U+2009,U+200A,U+2011,U+2013,U+2014,\
U+2018,U+2019,U+201C,U+201D,U+2022,U+2026,U+202F,U+2030,U+2032,U+2039,U+203A,U+20AC,U+2190-2193,U+2212,U+2248,U+2260,\
U+2264,U+2265,U+25B2,U+25BC,U+25CF,U+25A0" --layout-features='kern,tnum,liga,calt,case'
```

fpdf2 embeds only the glyphs a document uses. A character outside the subset prints as a blank box: add it to the
list and run the command again on the original files.
