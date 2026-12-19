#!/usr/bin/env python3
"""Zero-dependency blind A/B staging and reporting tool for gauntlet-loop.

Subcommands:
  stage   --bar <file> [--bar <file>...] --candidate <file> [--candidate <file>...]
          --out-dir <dir> [--label <name>] [--mode vs-bar|regression]
          [--round <int>] [--seed <int>]
  reveal  --manifest <file> --winner <A|B> [--gap <text>] [--notes <text>]
  report  --out-dir <dir> [--output <file>] [--title <text>]
  clean   --out-dir <dir> [--keep-report]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import random
import re
import secrets
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, NoReturn, TypedDict

SlotKey = Literal["A", "B"]
RoleKey = Literal["bar", "candidate"]
ModeKey = Literal["vs-bar", "regression"]

_SAFE_LABEL_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_VALID_SLOTS: tuple[SlotKey, SlotKey] = ("A", "B")
_VALID_ROLES: frozenset[str] = frozenset({"bar", "candidate"})
_VALID_MODES: frozenset[str] = frozenset({"vs-bar", "regression"})
_MAX_NOTE_CHARS = 1000
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_TEXT_CHARS = 6000
_MAX_TEXT_READ_BYTES = _MAX_TEXT_CHARS * 4 + 256

_IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".md", ".txt", ".json", ".py", ".ts", ".tsx", ".js", ".jsx",
        ".html", ".css", ".yml", ".yaml", ".toml", ".log", ".csv", ".sh",
    }
)


class SlotEntry(TypedDict, total=False):
    role: RoleKey
    source: str
    blind_path: str
    sources: list[str]
    blind_paths: list[str]


class RevealRecord(TypedDict):
    winner_slot: SlotKey
    winner_role: RoleKey
    candidate_won: bool
    gap: str
    notes: str
    revealed_at: str


class Manifest(TypedDict, total=False):
    pair_id: str
    piece: str
    created_at: str
    mode: ModeKey
    round: int | None
    artifact_count: int
    slots: dict[SlotKey, SlotEntry]
    reveal: RevealRecord | None


def _fail(message: str, code: int = 2) -> NoReturn:
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(code)


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _sanitize_label(raw_label: str) -> str:
    return _SAFE_LABEL_RE.sub("-", raw_label.strip()).strip("-_") or "piece"


def _sanitize_text(raw: str, limit: int = _MAX_NOTE_CHARS) -> str:
    cleaned = raw.strip()
    if len(cleaned) > limit:
        return cleaned[: max(0, limit - 1)].rstrip() + "…"
    return cleaned


def _validate_regular_file(path_str: str, flag_name: str) -> Path:
    path = Path(path_str).expanduser().resolve()
    if not path.exists():
        _fail(f"{flag_name} does not exist: {path}")
    if not path.is_file():
        _fail(f"{flag_name} is not a regular file: {path}")
    return path


def _make_pair_id(label: str, seed: int | None) -> str:
    if seed is None:
        suffix = secrets.token_hex(4)
    else:
        suffix = hashlib.sha256(f"{label}:{seed}".encode("utf-8")).hexdigest()[:8]
    return f"{label}-{suffix}"


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.tmp.",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    except OSError as exc:
        _fail(f"Failed to write file {path}: {exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _cmd_stage(args: argparse.Namespace) -> None:
    bar_raw_list: list[str] = args.bar
    cand_raw_list: list[str] = args.candidate
    if len(bar_raw_list) < 1 or len(cand_raw_list) < 1:
        _fail("At least one --bar and one --candidate file are required.")
    if len(bar_raw_list) != len(cand_raw_list):
        _fail(
            f"Mismatched artifact counts: got {len(bar_raw_list)} --bar file(s) "
            f"and {len(cand_raw_list)} --candidate file(s)."
        )

    bar_files = [_validate_regular_file(p, "--bar") for p in bar_raw_list]
    cand_files = [_validate_regular_file(p, "--candidate") for p in cand_raw_list]
    artifact_count = len(bar_files)

    if args.mode not in _VALID_MODES:
        _fail(f"Invalid --mode '{args.mode}': expected 'vs-bar' or 'regression'")
    mode: ModeKey = "regression" if args.mode == "regression" else "vs-bar"

    round_num: int | None = args.round
    if round_num is not None and round_num < 1:
        _fail(f"Invalid --round '{round_num}': must be >= 1")

    out_dir = Path(args.out_dir).expanduser().resolve()
    piece = _sanitize_label(args.label)
    seed: int | None = args.seed

    pair_id = _make_pair_id(piece, seed)
    rng: random.Random = random.Random(seed) if seed is not None else secrets.SystemRandom()
    candidate_is_a: bool = rng.randrange(2) == 0

    blind_dir = out_dir / "blind" / pair_id
    sealed_dir = out_dir / "sealed"
    try:
        if blind_dir.exists() or blind_dir.is_symlink():
            shutil.rmtree(blind_dir) if blind_dir.is_dir() and not blind_dir.is_symlink() else blind_dir.unlink()
        blind_dir.mkdir(parents=True, exist_ok=True)
        sealed_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _fail(f"Failed to create staging directories under {out_dir}: {exc}")

    mapping: dict[SlotKey, tuple[RoleKey, list[Path]]] = (
        {"A": ("candidate", cand_files), "B": ("bar", bar_files)}
        if candidate_is_a
        else {"A": ("bar", bar_files), "B": ("candidate", cand_files)}
    )

    pad_width = max(2, len(str(artifact_count)))
    slots: dict[SlotKey, SlotEntry] = {}
    for slot in _VALID_SLOTS:
        role, src_list = mapping[slot]
        if artifact_count == 1:
            src = src_list[0]
            dest = blind_dir / f"option_{slot}{src.suffix.lower()}"
            try:
                shutil.copyfile(src, dest)
            except OSError as exc:
                _fail(f"Failed to copy {src} to {dest}: {exc}")
            slots[slot] = {
                "role": role,
                "source": str(src),
                "blind_path": str(dest),
                "sources": [str(src)],
                "blind_paths": [str(dest)],
            }
        else:
            slot_dir = blind_dir / f"option_{slot}"
            slot_dir.mkdir(parents=True, exist_ok=True)
            dest_list: list[str] = []
            for idx, src in enumerate(src_list, start=1):
                dest = slot_dir / f"item_{idx:0{pad_width}d}{src.suffix.lower()}"
                try:
                    shutil.copyfile(src, dest)
                except OSError as exc:
                    _fail(f"Failed to copy {src} to {dest}: {exc}")
                dest_list.append(str(dest))
            slots[slot] = {
                "role": role,
                "source": str(src_list[0]),
                "blind_path": str(slot_dir),
                "sources": [str(s) for s in src_list],
                "blind_paths": dest_list,
            }

    manifest: Manifest = {
        "pair_id": pair_id,
        "piece": piece,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "round": round_num,
        "artifact_count": artifact_count,
        "slots": slots,
        "reveal": None,
    }
    manifest_path = sealed_dir / f"{pair_id}.json"
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    _emit(
        {
            "pair_id": pair_id,
            "piece": piece,
            "round": round_num,
            "artifact_count": artifact_count,
            "option_a": slots["A"]["blind_path"],
            "option_b": slots["B"]["blind_path"],
            "option_a_files": slots["A"]["blind_paths"],
            "option_b_files": slots["B"]["blind_paths"],
            "manifest": str(manifest_path),
        }
    )


def _check_manifest_structure(data: Any) -> str | None:
    if not isinstance(data, dict):
        return "Invalid manifest format (expected JSON object)"
    for key in ("pair_id", "piece", "created_at", "slots"):
        if key not in data:
            return f"Manifest missing required key '{key}'"
    slots = data["slots"]
    if not isinstance(slots, dict):
        return "Manifest 'slots' must be an object"
    for slot in _VALID_SLOTS:
        entry = slots.get(slot)
        if not isinstance(entry, dict):
            return f"Manifest missing slot '{slot}'"
        if entry.get("role") not in _VALID_ROLES:
            return f"Manifest slot '{slot}' has invalid role"
        if not isinstance(entry.get("source"), str) or not isinstance(entry.get("blind_path"), str):
            return f"Manifest slot '{slot}' missing path fields"
    if slots["A"]["role"] == slots["B"]["role"]:
        return "Manifest slots A and B must have distinct roles"
    mode = data.get("mode")
    if mode is not None and mode not in _VALID_MODES:
        return f"Manifest has invalid mode '{mode}'"
    return None


def _manifest_mode(manifest: Manifest) -> ModeKey:
    return "regression" if manifest.get("mode") == "regression" else "vs-bar"


def _cmd_reveal(args: argparse.Namespace) -> None:
    manifest_path = _validate_regular_file(args.manifest, "--manifest")
    winner_raw = args.winner.strip().upper()
    if winner_raw not in _VALID_SLOTS:
        _fail(f"Invalid --winner '{args.winner}': expected 'A' or 'B'")
    winner_slot: SlotKey = "A" if winner_raw == "A" else "B"
    loser_slot: SlotKey = "B" if winner_slot == "A" else "A"

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"Failed to read manifest {manifest_path}: {exc}")

    err = _check_manifest_structure(data)
    if err:
        _fail(f"{err}: {manifest_path}")
    manifest: Manifest = data

    winner_entry = manifest["slots"][winner_slot]
    loser_entry = manifest["slots"][loser_slot]
    candidate_won = winner_entry["role"] == "candidate"
    gap = _sanitize_text(args.gap)
    notes = _sanitize_text(args.notes)

    manifest["reveal"] = {
        "winner_slot": winner_slot,
        "winner_role": winner_entry["role"],
        "candidate_won": candidate_won,
        "gap": gap,
        "notes": notes,
        "revealed_at": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    _emit(
        {
            "pair_id": manifest["pair_id"],
            "piece": manifest["piece"],
            "winner_slot": winner_slot,
            "winner_role": winner_entry["role"],
            "candidate_won": candidate_won,
            "winner_source": winner_entry["source"],
            "loser_source": loser_entry["source"],
            "mode": _manifest_mode(manifest),
            "round": manifest.get("round"),
            "gap": gap,
            "notes": notes,
        }
    )


def _is_valid_reveal(manifest: Manifest) -> bool:
    reveal = manifest.get("reveal")
    if not isinstance(reveal, dict):
        return False
    ws = reveal.get("winner_slot")
    wr = reveal.get("winner_role")
    cw = reveal.get("candidate_won")
    ra = reveal.get("revealed_at")
    if ws not in _VALID_SLOTS or wr not in _VALID_ROLES:
        return False
    if not isinstance(cw, bool) or not isinstance(ra, str):
        return False
    return wr == manifest["slots"][ws]["role"] and cw == (wr == "candidate")


def _render_artifact(path_str: str, label: str, display_name: str) -> str:
    path = Path(path_str)
    safe_name = html.escape(display_name, quote=True)
    if not path.is_file():
        return f'<div class="state" role="status"><strong>No disponible</strong><span>{safe_name}</span></div>'
    ext = path.suffix.lower()
    if ext in _IMAGE_MIME_TYPES and path.stat().st_size <= _MAX_IMAGE_BYTES:
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        mime = _IMAGE_MIME_TYPES[ext]
        safe_label = html.escape(label, quote=True)
        return f'<figure><img loading="lazy" src="data:{mime};base64,{encoded}" alt="{safe_label}: {safe_name}"><figcaption>{safe_name}</figcaption></figure>'
    if ext in _TEXT_EXTENSIONS:
        with path.open("rb") as handle:
            raw = handle.read(_MAX_TEXT_READ_BYTES)
            more = bool(handle.read(1))
        decoded = raw.decode("utf-8", errors="replace")
        truncated = more or len(decoded) > _MAX_TEXT_CHARS
        snippet = html.escape(decoded[:_MAX_TEXT_CHARS], quote=True)
        note = '<div class="trunc">Vista previa truncada a 6.000 caracteres.</div>' if truncated else ""
        return f'<div class="text-box"><div class="meta">{safe_name}</div><pre><code>{snippet}</code></pre>{note}</div>'
    return f'<div class="state" role="status"><strong>Binario</strong><span>{safe_name}</span></div>'


def _build_report_html(title: str, manifests: list[Manifest], pending: int, pieces: list[str]) -> str:
    safe_title = html.escape(title, quote=True)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    passed = sum(
        1 for m in manifests if _manifest_mode(m) == "vs-bar" and bool(m["reveal"]["candidate_won"])  # type: ignore[index]
    )
    regressions = sum(1 for m in manifests if _manifest_mode(m) == "regression")

    cards: list[str] = []
    for m in manifests:
        rev = m["reveal"]
        assert rev is not None
        mode = _manifest_mode(m)
        cand_won = bool(rev["candidate_won"])
        badge_cls = "win" if cand_won else "loss"
        outcome = (
            ("Promovido" if cand_won else "Mantenido anterior")
            if mode == "regression"
            else ("Candidato ganó" if cand_won else "Listón ganó")
        )
        bar_slot = "A" if m["slots"]["A"]["role"] == "bar" else "B"
        cand_slot = "B" if bar_slot == "A" else "A"
        bar_entry = m["slots"][bar_slot]
        cand_entry = m["slots"][cand_slot]
        bar_title = "Mejor previo" if mode == "regression" else "Listón (Referencia)"
        cand_title = "Nueva ronda" if mode == "regression" else "Candidato"
        bar_path = bar_entry["blind_path"] if Path(bar_entry["blind_path"]).is_file() else bar_entry["source"]
        cand_path = cand_entry["blind_path"] if Path(cand_entry["blind_path"]).is_file() else cand_entry["source"]
        gap_html = (
            f'<div class="detail"><strong>Mayor brecha:</strong> {html.escape(rev["gap"], quote=True)}</div>'
            if rev.get("gap")
            else ""
        )
        rnd = f'<span class="badge">Ronda {m["round"]}</span>' if isinstance(m.get("round"), int) else ""
        cards.append(
            f'<article class="card" data-mode="{mode}" data-outcome="{"cand" if cand_won else "bar"}" '
            f'data-piece="{html.escape(m["piece"].lower(), quote=True)}">'
            f'<header><div><h2>{html.escape(m["piece"], quote=True)}</h2><code>{html.escape(m["pair_id"], quote=True)}</code></div>'
            f'<div class="badges">{rnd}<span class="badge">{mode}</span><span class="badge {badge_cls}">{outcome} (slot {rev["winner_slot"]})</span></div></header>'
            f'<div class="grid">'
            f'<section class="side{" winner" if rev["winner_slot"] == bar_slot else ""}"><h3>{bar_title} · Slot {bar_slot}</h3>'
            f'{_render_artifact(bar_path, bar_title, Path(bar_entry["source"]).name)}</section>'
            f'<section class="side{" winner" if rev["winner_slot"] == cand_slot else ""}"><h3>{cand_title} · Slot {cand_slot}</h3>'
            f'{_render_artifact(cand_path, cand_title, Path(cand_entry["source"]).name)}</section>'
            f'</div>{gap_html}</article>'
        )

    body = "\n".join(cards) if cards else '<div class="empty">Sin evaluaciones reveladas todavía.</div>'
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <style>
    :root {{ --bg:#0d1117; --surface:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --win:#238636; --loss:#da3633; --accent:#2f81f7; color-scheme: dark; }}
    @media (prefers-color-scheme: light) {{ :root:not([data-theme="dark"]) {{ --bg:#f6f8fa; --surface:#fff; --border:#d0d7de; --text:#1f2328; --muted:#57606a; color-scheme: light; }} }}
    :root[data-theme="light"] {{ --bg:#f6f8fa; --surface:#fff; --border:#d0d7de; --text:#1f2328; --muted:#57606a; color-scheme: light; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); line-height:1.5; }}
    .wrap {{ max-width:1280px; margin:0 auto; padding:24px; }}
    .top {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; margin-bottom:20px; }}
    .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; margin-bottom:20px; }}
    .kpi {{ background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:12px 16px; }}
    .kpi .v {{ font-size:1.6rem; font-weight:700; }}
    .kpi .l {{ font-size:0.8rem; color:var(--muted); text-transform:uppercase; }}
    .card {{ background:var(--surface); border:1px solid var(--border); border-radius:12px; margin-bottom:18px; overflow:hidden; }}
    .card header {{ display:flex; flex-wrap:wrap; justify-content:space-between; gap:10px; padding:12px 16px; border-bottom:1px solid var(--border); }}
    .card h2 {{ margin:0; font-size:1.05rem; display:inline; margin-right:8px; }}
    .badges {{ display:flex; gap:6px; flex-wrap:wrap; }}
    .badge {{ padding:2px 10px; border-radius:999px; font-size:0.78rem; border:1px solid var(--border); }}
    .badge.win {{ border-color:var(--win); color:#4ade80; }}
    .badge.loss {{ border-color:var(--loss); color:#fb7185; }}
    .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; padding:14px; }}
    @media (max-width:800px) {{ .grid {{ grid-template-columns:1fr; }} }}
    .side {{ border:1px solid var(--border); border-radius:8px; padding:10px; background:var(--bg); }}
    .side.winner {{ border-color:var(--win); }}
    .side h3 {{ margin:0 0 8px; font-size:0.85rem; }}
    .meta {{ font-size:0.76rem; color:var(--muted); margin-bottom:4px; font-family:ui-monospace,monospace; }}
    pre {{ margin:0; max-height:360px; overflow:auto; padding:10px; background:var(--surface); border:1px solid var(--border); border-radius:6px; font-size:0.78rem; }}
    .detail {{ padding:10px 16px 14px; border-top:1px solid var(--border); font-size:0.9rem; }}
    .trunc {{ font-size:0.75rem; color:var(--muted); margin-top:4px; }}
    button {{ background:var(--surface); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:6px 12px; cursor:pointer; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div><h1>{safe_title}</h1><small style="color:var(--muted)">Generado {generated} · Pares sin revelar ocultos.</small></div>
      <button type="button" id="t" aria-pressed="false">Cambiar tema</button>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="l">Rondas reveladas</div><div class="v">{len(manifests)}</div></div>
      <div class="kpi"><div class="l">Victorias vs listón</div><div class="v">{passed}</div></div>
      <div class="kpi"><div class="l">Regresiones</div><div class="v">{regressions}</div></div>
      <div class="kpi"><div class="l">Piezas</div><div class="v">{len(pieces)}</div></div>
      <div class="kpi"><div class="l">Pendientes</div><div class="v">{pending}</div></div>
    </div>
    <main>{body}</main>
  </div>
  <script>
    (function(){{
      var b=document.getElementById("t"), r=document.documentElement;
      b.addEventListener("click",function(){{
        var dark=r.getAttribute("data-theme")!=="light";
        r.setAttribute("data-theme",dark?"light":"dark");
        b.setAttribute("aria-pressed",String(dark));
      }});
    }})();
  </script>
</body>
</html>
"""


def _cmd_report(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve() if args.output else (out_dir / "report.html")
    title = _sanitize_text(args.title, limit=200) or "Gauntlet Loop — Blind Evaluation Report"
    sealed_dir = out_dir / "sealed"
    revealed: list[Manifest] = []
    pending = 0
    skipped = 0

    if sealed_dir.is_dir():
        for mf in sorted(sealed_dir.glob("*.json")):
            try:
                raw = json.loads(mf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                skipped += 1
                continue
            if _check_manifest_structure(raw) is not None:
                skipped += 1
            elif _is_valid_reveal(raw):
                revealed.append(raw)
            elif raw.get("reveal") is None:
                pending += 1
            else:
                skipped += 1

    revealed.sort(key=lambda m: (str(m.get("created_at", "")), str(m.get("pair_id", ""))))
    pieces = sorted({str(m["piece"]) for m in revealed})
    _atomic_write_text(output_path, _build_report_html(title, revealed, pending, pieces))
    _emit(
        {
            "report_path": str(output_path),
            "revealed_count": len(revealed),
            "pending_unrevealed": pending,
            "skipped_invalid": skipped,
            "pieces": pieces,
        }
    )


def _cmd_clean(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    cleaned: list[str] = []
    for name in ("blind", "sealed"):
        target = out_dir / name
        if target.exists() or target.is_symlink():
            shutil.rmtree(target) if target.is_dir() and not target.is_symlink() else target.unlink()
            cleaned.append(str(target))
    if not args.keep_report:
        report_file = out_dir / "report.html"
        if report_file.exists() or report_file.is_symlink():
            report_file.unlink()
            cleaned.append(str(report_file))
    _emit({"cleaned": cleaned})


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blind_pair.py")
    sub = parser.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("stage")
    sp.add_argument("--bar", action="append", required=True)
    sp.add_argument("--candidate", action="append", required=True)
    sp.add_argument("--out-dir", required=True)
    sp.add_argument("--label", default="piece")
    sp.add_argument("--mode", choices=("vs-bar", "regression"), default="vs-bar")
    sp.add_argument("--round", type=int, default=None)
    sp.add_argument("--seed", type=int, default=None)
    sp.set_defaults(func=_cmd_stage)

    rp = sub.add_parser("reveal")
    rp.add_argument("--manifest", required=True)
    rp.add_argument("--winner", required=True)
    rp.add_argument("--gap", default="")
    rp.add_argument("--notes", default="")
    rp.set_defaults(func=_cmd_reveal)

    rep = sub.add_parser("report")
    rep.add_argument("--out-dir", required=True)
    rep.add_argument("--output", default=None)
    rep.add_argument("--title", default="Gauntlet Loop — Blind Evaluation Report")
    rep.set_defaults(func=_cmd_report)

    cp = sub.add_parser("clean")
    cp.add_argument("--out-dir", required=True)
    cp.add_argument("--keep-report", action="store_true")
    cp.set_defaults(func=_cmd_clean)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
