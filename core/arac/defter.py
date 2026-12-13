"""Lucy's notebook tool (one mind, move 2): read and write her own notebook pages (`core/mind/notebook.py`).

Her own space is free of approvals: one fixed `yerel_yazma` class on her own store (`lucy_kendi`, no path ownership;
red_line's content/scope checks stay). Brain channel only.
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin", "yasam"})   # + her life loop (`el`, `self_act._el`)


def _defter(args: dict, b) -> str:
    del b
    from core.mind import notebook

    eylem = str(args.get("eylem") or "liste")
    sayfa = str(args.get("sayfa") or "").strip()
    if eylem == "liste":
        ps = notebook.sayfalar()
        if not ps:
            return "Defterin boş."
        return "Defterin:\n" + "\n".join(f"- «{p['baslik']}» — {p['durum']}"
                                         + (f" ({p['kapanis']})" if p.get("kapanis") else "")
                                         + f", güncellendi {p['guncellendi']}" for p in ps[:40])
    if not sayfa:
        return "DEFTER: hangi sayfa? 'sayfa' alanına sayfanın adını yaz."
    if eylem == "oku":
        return notebook.oku(sayfa)
    if eylem == "kapat":
        return notebook.kapat(sayfa, str(args.get("kapanis") or ""))
    if eylem == "yaz":
        return notebook.yaz(sayfa, neden=str(args.get("neden") or ""), yaptim=str(args.get("yaptim") or ""),
                            olmadi=str(args.get("olmadi") or ""), sirada=str(args.get("sirada") or ""))
    return f"DEFTER: bilinmeyen eylem ({eylem}); liste, oku, yaz ya da kapat."


ARACLAR = (
    Arac(
        ad="defter",
        tarif=("Kendi defterin (kendi alanında 'Lucy Defteri'): her hedefin ya da ilgin için bir sayfa — neden "
               "istediğin, ne yaptığın, neyin olmadığı, sırada ne olduğu. Kendi işine girişmeden ya da bir işi yeniden "
               "denemeden önce o sayfayı oku; bir şey denediğinde, bir şey olmadığında ya da vazgeçtiğinde kendi "
               "sözünle yaz. Sadece senin; onay gerekmez. 'yaz': neden/sırada üzerine yazılır, yaptım/olmadı tarihli "
               "satır olarak eklenir; yeni ad yeni sayfa açar."),
        sema={"type": "object",
              "properties": {"eylem": {"type": "string", "enum": ["liste", "oku", "yaz", "kapat"],
                                       "description": "liste: sayfalar; oku: bir sayfa; yaz: aç/güncelle; kapat: bitir."},
                             "sayfa": {"type": "string", "description": "Sayfanın adı (hedefin ya da ilgin)."},
                             "neden": {"type": "string", "description": "Neden istiyorsun (kendi sözünle)."},
                             "yaptim": {"type": "string", "description": "Ne yaptın (bir satır)."},
                             "olmadi": {"type": "string", "description": "Ne olmadı, neden (bir satır)."},
                             "sirada": {"type": "string", "description": "Sırada ne var."},
                             "kapanis": {"type": "string", "description": "kapat: neden kapanıyor."}},
              "required": ["eylem"]},
        yurut=_defter,
        etki="yerel_yazma",
        olgular=Olgular(hedef="lucy_kendi"),
        aileler=("bellek",),
        kanallar=_BEYIN, grup="yeni", sira=1600, kendi_cikti=True,   # appended at the very end (golden prefix intact)
    ),
)
