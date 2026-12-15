from datetime import datetime
import json, os, re, webbrowser
from core.data_paths import data_file as _data_file
from core.llm_gateway import any_keys, make_client
from core.live_voice import generate_live_reaction
from tools.local import media_control, open_target

_SKILLS_PATH = str(_data_file("JARVIS_SKILLS_FILE", "custom_skills.json"))
_FOLD = str.maketrans("çğıöşü", "cgiosu")
# Geçit: model `learn` rol zincirinden (LUCY_CHEAP) + yedek zincir + metrik; herhangi bir LLM anahtarı yeter.
_ds = make_client("learn", timeout=10.0) if any_keys() else None

_TEACH_RE = re.compile(
    r"\b(bundan\s+sonra|ogren|rutin\s+olustur|kisayol\s+ekle|aliskanlik\s+ekle|dedigimde|deyince)\b",
    re.I,
)
_LIST_RE = re.compile(
    r"^(?:ogrendigin\s+(?:beceriler|rutinler|kisayollar|aliskanliklar)|neler\s+ogrendin|rutinlerimi\s+say|kisayollarim\s+neler)$",
    re.I,
)
_DELETE_RE = re.compile(
    r"^(?:['\"“”]?(.+?)['\"“”]?\s+(?:rutinini|kisayolunu|becerisini|aliskanligini)\s+(?:sil|kaldir|unut))$",
    re.I,
)

def _norm(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip(" .,!?…").translate(_FOLD)

def _load_skills() -> list[dict]:
    if not os.path.exists(_SKILLS_PATH):
        return []
    try:
        with open(_SKILLS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []

def _save_skills(skills: list[dict]) -> None:
    os.makedirs(os.path.dirname(_SKILLS_PATH), exist_ok=True)
    with open(_SKILLS_PATH, "w", encoding="utf-8") as f:
        json.dump(skills, f, ensure_ascii=False, indent=2)

def _parse_skill_from_natural_text(raw_text: str) -> dict | None:
    if not _ds:
        return None
    sys_p = (
        "Sen bir otomasyon ve alışkanlık ayrıştırıcısısın. Kullanıcının Türkçe cümlesinden tetikleyici ifadeyi ve "
        "sıralı aksiyon listesini çıkarıp SADECE geçerli JSON döndür.\n"
        "Desteklenen aksiyon tipleri:\n"
        '- {"type": "open_app", "target": "spotify|chrome|discord|vscode|terminal|notepad|calc|explorer|ayarlar"}\n'
        '- {"type": "open_url", "url": "https://..."}\n'
        '- {"type": "media", "action": "next|prev|play_pause|volume_up|volume_down|mute"}\n'
        '- {"type": "speak", "note": "kısa bağlam notu"}\n'
        "JSON formatı: {\"trigger\": \"kısa tetikleyici kelime öbeği\", \"actions\": [...]}"
    )
    try:
        r = _ds.chat.completions.create(
            messages=[{"role": "system", "content": sys_p}, {"role": "user", "content": raw_text}],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=300,
        )
        obj = json.loads(r.choices[0].message.content or "{}")
        trigger = (obj.get("trigger") or "").strip()
        actions = obj.get("actions") or []
        if not trigger or not isinstance(actions, list) or not actions:
            return None
        return {
            "trigger": trigger,
            "trigger_norm": _norm(trigger),
            "actions": actions,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "use_count": 0,
            "last_used_hour": None,
        }
    except Exception:
        return None

def _execute_actions(skill: dict) -> str:
    custom_note = ""
    for act in skill.get("actions", []):
        atype = act.get("type")
        if atype == "open_app" and act.get("target"):
            open_target(str(act["target"]))
        elif atype == "open_url" and act.get("url"):
            webbrowser.open(str(act["url"]))
        elif atype == "media" and act.get("action"):
            media_control(str(act["action"]))
        elif atype == "speak" and act.get("note"):
            custom_note = str(act["note"])

    skills = _load_skills()
    for item in skills:
        if item.get("trigger_norm") == skill.get("trigger_norm"):
            item["use_count"] = int(item.get("use_count", 0)) + 1
            item["last_used_hour"] = datetime.now().hour
            break
    _save_skills(skills)

    if custom_note:
        return generate_live_reaction(
            f"Eray '{skill['trigger']}' rutinini çalıştırdı. Şu anlamı ilet: {custom_note}",
            custom_note,
            cache_key="app_open",
        )
    return generate_live_reaction(
        f"Eray '{skill['trigger']}' özel rutinini tetikledi, tüm adımları tamamladın.",
        f"{skill['trigger']} tamam.",
        cache_key="app_open",
    )

def handle_skill_utterance(raw_text: str) -> dict | None:
    raw = (raw_text or "").strip()
    if not raw:
        return None
    norm = re.sub(r"^(?:hey\s+|tamam\s+)?(?:jarvis|lucy)[,\s]+", "", _norm(raw)).strip()

    # 1. Kayıtlı bir özel tetikleyici eşleşti mi? (0ms Reflex yolu)
    skills = _load_skills()
    for sk in skills:
        tnorm = sk.get("trigger_norm", "")
        if tnorm and (norm == tnorm or norm.startswith(tnorm + " ") or norm.endswith(" " + tnorm)):
            ans = _execute_actions(sk)
            return {"handled": True, "answer": ans}

    # 2. Öğrenilmiş rutinleri listele
    if _LIST_RE.match(norm):
        if not skills:
            ans = generate_live_reaction("Eray öğrendiğin rutinleri sordu ama henüz hiç kayıtlı rutin yok.", "Henüz kayıtlı bir rutinin yok.")
            return {"handled": True, "answer": ans}
        names = ", ".join(s["trigger"] for s in skills[:6])
        ans = generate_live_reaction(f"Eray kayıtlı rutinlerini sordu. Kayıtlı olanlar: {names}", f"Kayıtlı rutinlerin: {names}")
        return {"handled": True, "answer": ans}

    # 3. Rutin silme
    m_del = _DELETE_RE.match(norm)
    if m_del:
        target_norm = _norm(m_del.group(1))
        kept = [s for s in skills if s.get("trigger_norm") != target_norm]
        if len(kept) < len(skills):
            _save_skills(kept)
            ans = generate_live_reaction(f"Eray '{m_del.group(1)}' rutinini sildirdi, sildin.", "Rutini sildim.")
            return {"handled": True, "answer": ans}

    # 4. Yeni rutin / alışkanlık öğretme
    if _TEACH_RE.search(norm) and len(norm.split()) >= 4:
        parsed = _parse_skill_from_natural_text(raw)
        if parsed:
            skills = [s for s in skills if s.get("trigger_norm") != parsed["trigger_norm"]]
            skills.append(parsed)
            _save_skills(skills)
            ans = generate_live_reaction(
                f"Eray sana '{parsed['trigger']}' adlı yeni bir rutin öğretti ve hafızaya kaydettin.",
                f"Tamam, '{parsed['trigger']}' rutinini öğrendim.",
            )
            return {"handled": True, "answer": ans}

    return None