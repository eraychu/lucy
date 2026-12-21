"""Dilim 2-A: exact-name target guards for UI tree lookup and local edit_file."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import local, ui_tree, uia_hands  # noqa: E402


class _Rect:
    def __init__(self, w: int = 120, h: int = 24):
        self.left, self.top = 0, 0
        self.right, self.bottom = w, h

    def width(self) -> int:
        return self.right - self.left

    def height(self) -> int:
        return self.bottom - self.top


class _Ctrl:
    def __init__(self, name: str, ctype: str, children=(), w: int = 120, h: int = 24):
        self.Name = name
        self.ControlTypeName = ctype
        self.BoundingRectangle = _Rect(w, h)
        self._children = list(children)

    def GetChildren(self):
        return list(self._children)


def _root(*children):
    return _Ctrl("", "WindowControl", children)


def _auto_patch():
    return patch.object(ui_tree, "auto", SimpleNamespace(GetForegroundControl=lambda: None))


class _BrokenRoot:
    def GetChildren(self):
        raise RuntimeError("stub failure")


def test_exact_only_selection() -> None:
    edit = _Ctrl("Ada", "EditControl")
    root = _root(_Ctrl("Ada Ek", "EditControl"), edit, _Ctrl("Ada Eski", "EditControl"))
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=root) is edit
        assert ui_tree._find_control_by_name("  ada  ", prefer_edit=True, root=root) is edit
        assert ui_tree._find_control_by_name("Ad", prefer_edit=True, root=root) is None
        assert ui_tree._find_control_by_name("Ada Ek", prefer_edit=True, root=root) is not edit

    button = _Ctrl("Ada", "ButtonControl")
    root_b = _root(_Ctrl("Ada Ek", "ButtonControl"), button)
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=False, root=root_b) is button


def test_missing_partial_names_list_similar_and_refuse() -> None:
    only = _root(_Ctrl("Ada Ek", "EditControl"))
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=only) is None
        msg = ui_tree._control_not_found_message("Ada", prefer_edit=True, root=only)
    assert msg.startswith("BULUNAMADI:"), msg
    assert "Ada Ek" in msg and "tam eşleşmedi" in msg, msg
    assert "Tahmin etmedim, tam adıyla seç veya Eray'a sor." in msg, msg

    both = _root(_Ctrl("Ada Eski", "EditControl"), _Ctrl("Ada Ek", "EditControl"))
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=both) is None
        msg = ui_tree._control_not_found_message("Ada", prefer_edit=True, window="Pencere", root=both)
    assert "Ada Eski" in msg and "Ada Ek" in msg, msg
    assert msg.index("Ada Eski") < msg.index("Ada Ek"), msg

    words = _root(_Ctrl("Eski Ada", "ButtonControl"))
    msg = ui_tree._control_not_found_message("Ada Eski", prefer_edit=False, root=words)
    assert "Eski Ada" in msg and "benzerleri:" in msg, msg


def test_duplicate_exact_best_tier_refuses() -> None:
    root = _root(_Ctrl("Ada", "EditControl"), _Ctrl("ada", "EditControl"))
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=root) is None
        msg = ui_tree._control_not_found_message("Ada", prefer_edit=True, root=root)
    assert msg.startswith("YAPILMADI —"), msg
    assert "birden fazla" in msg and "(2 adet)" in msg and "Eray'a sor" in msg, msg
    assert "metin kutusu" in msg, msg

    buttons = _root(_Ctrl("Ada", "ButtonControl"), _Ctrl("Ada", "ButtonControl"))
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=False, root=buttons) is None
        msg = ui_tree._control_not_found_message("Ada", prefer_edit=False, root=buttons)
    assert msg.startswith("YAPILMADI —") and "(2 adet)" in msg and "UI öğesi" in msg, msg


def test_prefer_edit_and_clickable_tiers() -> None:
    text = _Ctrl("Ada", "TextControl")
    button = _Ctrl("Ada", "ButtonControl")
    root = _root(text, button)
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=False, root=root) is button
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=root) is None

    edit = _Ctrl("Ada", "EditControl")
    mixed = _root(button, edit)
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=mixed) is edit
        assert ui_tree._find_control_by_name("Ada", prefer_edit=False, root=mixed) is button


def test_message_fallbacks_and_broken_roots() -> None:
    with _auto_patch():
        fallback_edit = ui_tree._control_not_found_message("Ada", prefer_edit=True, root=_root())
        assert fallback_edit == "BULUNAMADI: 'Ada' isimli metin kutusu aktif pencerede yok.", fallback_edit
        fallback_ui = ui_tree._control_not_found_message("Ada", prefer_edit=False, window="WhatsApp", root=None)
        assert fallback_ui == "BULUNAMADI: 'Ada' isimli UI öğesi seçilen pencerede yok.", fallback_ui
        assert ui_tree._control_not_found_message("Ada", prefer_edit=True, root=_BrokenRoot()) == fallback_edit
        assert ui_tree._control_not_found_message("Ada", prefer_edit=True, root=object()) == fallback_edit


def test_turkish_casefold_and_single_walk_and_root_none() -> None:
    btn_iptal = _Ctrl("İptal", "ButtonControl")
    btn_cikis = _Ctrl("ÇIKIŞ", "ButtonControl")
    btn_kir = _Ctrl("kır", "ButtonControl")
    btn_kir2 = _Ctrl("kir", "ButtonControl")
    root = _root(btn_iptal, btn_cikis, btn_kir, btn_kir2)
    with _auto_patch():
        assert ui_tree._find_control_by_name("iptal", prefer_edit=False, root=root) is btn_iptal
        assert ui_tree._find_control_by_name("İPTAL", prefer_edit=False, root=root) is btn_iptal
        assert ui_tree._find_control_by_name("Çıkış", prefer_edit=False, root=root) is btn_cikis
        assert ui_tree._find_control_by_name("kır", prefer_edit=False, root=root) is btn_kir
        assert ui_tree._find_control_by_name("kir", prefer_edit=False, root=root) is btn_kir2

    # root=None uses GetForegroundControl for diagnostics too, and _resolve_control walks only once
    walks = 0

    class _CountingRoot(_Ctrl):
        def GetChildren(self):
            nonlocal walks
            walks += 1
            return super().GetChildren()

    fg = _CountingRoot("", "WindowControl", (_Ctrl("Ada Ek", "EditControl"), _Ctrl("Ada Eski", "EditControl")))
    with patch.object(ui_tree, "auto", SimpleNamespace(GetForegroundControl=lambda: fg)):
        ctrl, msg = ui_tree._resolve_control("Ada", prefer_edit=True, root=None)
    assert ctrl is None
    assert "Ada Ek" in msg and "Ada Eski" in msg, msg
    assert walks == 1, f"expected single UIA walk, got {walks}"


def test_invisible_or_empty_controls_ignored() -> None:
    hidden = _Ctrl("Ada", "EditControl", w=1, h=1)
    empty_name = _Ctrl("", "EditControl")
    root = _root(hidden, empty_name)
    with _auto_patch():
        assert ui_tree._find_control_by_name("Ada", prefer_edit=True, root=root) is None
    msg = ui_tree._control_not_found_message("Ada", prefer_edit=True, root=root)
    assert msg == "BULUNAMADI: 'Ada' isimli metin kutusu aktif pencerede yok.", msg


def test_similar_dedup_order_and_limit() -> None:
    names = ["Ada 1", "Ada 2", "ada 2", "Ada 3", "Ada 4", "Ada 5", "Ada 6"]
    root = _root(*[_Ctrl(n, "EditControl") for n in names])
    msg = ui_tree._control_not_found_message("Ada", prefer_edit=True, root=root)
    listed = msg.split("benzerleri: ", 1)[1].split(". Tahmin", 1)[0].split(", ")
    assert listed == ["Ada 1", "Ada 2", "Ada 3", "Ada 4", "Ada 5"], listed


def test_backend_resolve_uses_guard_message() -> None:
    root = _root(_Ctrl("Ada Ek", "EditControl"), _Ctrl("Ada Eski", "EditControl"))
    backend = uia_hands.Backend()
    with patch.object(ui_tree, "_root_control", lambda window="", need_front=False: (root, "")), _auto_patch():
        target, err = backend.resolve("Ada", "TestPencere", True)
    assert target is None, target
    assert err.startswith("BULUNAMADI:"), err
    assert "tam eşleşmedi" in err and "Ada Ek" in err and "Ada Eski" in err, err
    assert "Tahmin etmedim, tam adıyla seç veya Eray'a sor." in err, err


def test_local_edit_missing_similar_and_existing() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_similar_guard_"))
    try:
        ek = tmp / "Ada Ek.txt"
        eski = tmp / "Ada Eski.txt"
        ek.write_bytes(b"ek icerik\n")
        eski.write_bytes(b"eski icerik\n")
        missing = tmp / "Ada.txt"
        res = local.edit_file(str(missing), "eski", "yeni")
        assert res.startswith("HATA: Dosya bulunamadı:"), res
        assert "Aynı klasörde benzerleri:" in res, res
        assert "Ada Ek.txt" in res and "Ada Eski.txt" in res, res
        assert "Tahminle düzenleme; Eray'a hangisi olduğunu sor." in res, res
        assert not missing.exists()
        assert ek.read_bytes() == b"ek icerik\n" and eski.read_bytes() == b"eski icerik\n"

        ada = tmp / "Ada.txt"
        ada.write_bytes(b"hedef satir\n")
        res = local.edit_file(str(ada), "hedef", "guvenli")
        assert res.startswith("Başarılı:"), res
        assert ada.read_bytes() == b"guvenli satir\n"
        assert ek.read_bytes() == b"ek icerik\n" and eski.read_bytes() == b"eski icerik\n"

        empty = tmp / "Klasor"
        empty.mkdir()
        other = empty / "tamamen_farkli_belge_98765.dat"
        other.write_bytes(b"x")
        lone = empty / "zzz_hedef_98765.qwerty"
        res = local.edit_file(str(lone), "x", "y")
        assert res == f"HATA: Dosya bulunamadı: {lone}", res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    for test in (
        test_exact_only_selection,
        test_missing_partial_names_list_similar_and_refuse,
        test_duplicate_exact_best_tier_refuses,
        test_prefer_edit_and_clickable_tiers,
        test_message_fallbacks_and_broken_roots,
        test_turkish_casefold_and_single_walk_and_root_none,
        test_invisible_or_empty_controls_ignored,
        test_similar_dedup_order_and_limit,
        test_backend_resolve_uses_guard_message,
        test_local_edit_missing_similar_and_existing,
    ):
        test()
    print("OK: similar target guard tests passed")


if __name__ == "__main__":
    main()
