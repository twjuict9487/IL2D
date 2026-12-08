import os
import math
import time
import json
import pygame

try:
    from ..support.utils import clamp
    from ..gameplay import missions as game_missions
    from ..world.map import mobs_data, npc_data, blocktypes, player_data
    from ..support.i18n import tr
    from ..support.asset_resolver import (
        ensure_primed_from_file,
        resolve_image_candidates,
        resolve_atlas_candidates,
        resolve_folder_candidates,
    )
except ImportError:
    import sys
    import importlib

    _ROOT = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..")
    )
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    clamp = importlib.import_module("core.functions.support.utils").clamp
    game_missions = importlib.import_module("core.functions.gameplay.missions")
    _map_mod = importlib.import_module("core.functions.world.map")
    mobs_data = _map_mod.mobs_data
    npc_data = _map_mod.npc_data
    blocktypes = _map_mod.blocktypes
    player_data = _map_mod.player_data
    tr = importlib.import_module("core.functions.support.i18n").tr
    _asset_mod = importlib.import_module("core.functions.support.asset_resolver")
    ensure_primed_from_file = _asset_mod.ensure_primed_from_file
    resolve_image_candidates = _asset_mod.resolve_image_candidates
    resolve_atlas_candidates = _asset_mod.resolve_atlas_candidates
    resolve_folder_candidates = _asset_mod.resolve_folder_candidates
TILE_SIZE = 60
VIEWPORT = 12
FPS = 120
ESC_MENU_OPTIONS = [
    "item",
    "hotbar",
    "equipments",
    "team",
    "tutorial",
    "map",
    "objective",
    "story",
    "skill_tree",
    "save",
    "leave",
]
MAX_ANIM_FRAMES = 48
_IMAGE_CACHE = {}
_ANIM_CACHE = {}
_SPELL_ATLAS_CACHE = {}
_TILESET_CACHE = {}
_REPORTED_BAD_TILE_ROTATIONS = set()
_CAMPFIRE_ASSET_MISSING_REPORTED = False
_DIALOG_NPC_FALLBACK_IMAGE = {
    "dev": "noFilter_nobg.png",
    "priestess": "priestess_nobg.png",
    "carmen": "carmen_nobg.png",
    "closure": "Closure_nobg.png",
    "kaltsit": "头像_凯尔希.png",
    "ines": "头像_伊内丝.png",
    "monst3r": "头像_Mon3tr.png",
    "wisadel": "头像_维什戴尔.png",
    "shu": "头像_黍.png",
}


def _a(bt_meta, default=0.9):
    try:
        scale = float(bt_meta.get("draw_scale", default))
    except Exception:
        scale = float(default)
    return max(0.1, min(1.0, scale))


def _tile_rotation(bt_meta):
    if not isinstance(bt_meta, dict):
        return 0
    raw = bt_meta.get("rotation", 0)
    if isinstance(raw, bool):
        rotation = None
    elif isinstance(raw, int):
        rotation = raw
    elif isinstance(raw, str) and raw.strip() in {"0", "90", "180", "270"}:
        rotation = int(raw.strip())
    else:
        rotation = None
    if rotation in (0, 90, 180, 270):
        return rotation
    marker = (bt_meta.get("tileset_json"), bt_meta.get("tileset_ref"), raw)
    if marker not in _REPORTED_BAD_TILE_ROTATIONS:
        _REPORTED_BAD_TILE_ROTATIONS.add(marker)
        print(
            "[tileset] WARN: invalid tile rotation "
            f"{raw!r} for {marker[0]!r}/{marker[1]!r}; using 0"
        )
    return 0


ensure_primed_from_file(__file__)
_SYSTEM_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..")
)
_CLIPS_DIR = None
for _p in resolve_folder_candidates("clips"):
    if os.path.isdir(_p):
        _CLIPS_DIR = _p
        break
if _CLIPS_DIR is None:
    _CLIPS_DIR = os.path.join(_SYSTEM_ROOT, "clips")


def _b(filename, size=None):
    if not filename:
        return None
    cache_key = (filename, size)
    if cache_key in _IMAGE_CACHE:
        return _IMAGE_CACHE[cache_key]
    candidates = resolve_image_candidates(filename)
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            img = pygame.image.load(path).convert_alpha()
            if size:
                img = pygame.transform.smoothscale(img, (int(size[0]), int(size[1])))
            _IMAGE_CACHE[cache_key] = img
            return img
        except Exception:
            continue
    _IMAGE_CACHE[cache_key] = None
    return None


def _c(tileset_json_name, ref_name, size=None, rotation=0):
    if not tileset_json_name or not ref_name:
        return None
    rotation = _tile_rotation(
        {"tileset_json": tileset_json_name, "tileset_ref": ref_name, "rotation": rotation}
    )
    cache_key = (tileset_json_name, ref_name, rotation, size)
    if cache_key in _TILESET_CACHE:
        return _TILESET_CACHE[cache_key]
    for meta_path in resolve_atlas_candidates(tileset_json_name):
        if not os.path.isfile(meta_path):
            continue
        try:
            with open(meta_path, "r", encoding="utf-8-sig") as f:
                meta = json.load(f)
        except Exception:
            continue
        source_name = meta.get("source")
        selected = meta.get("selected", [])
        grid_exact = meta.get("grid_exact", {}) or {}
        exact_tiles = (
            grid_exact.get("tiles", []) if isinstance(grid_exact, dict) else []
        )
        if not source_name or not isinstance(selected, list):
            continue
        exact_by_rc = {}
        exact_by_name = {}
        if isinstance(exact_tiles, list):
            for item in exact_tiles:
                if not isinstance(item, dict):
                    continue
                try:
                    row = int(item.get("row", 0) or 0)
                    col = int(item.get("col", 0) or 0)
                    rect = (
                        int(item.get("x", 0) or 0),
                        int(item.get("y", 0) or 0),
                        int(item.get("w", 0) or 0),
                        int(item.get("h", 0) or 0),
                    )
                    exact_by_rc[row, col] = rect
                    exact_name = str(item.get("name", "") or "").strip()
                    if exact_name:
                        exact_by_name[exact_name] = rect
                except Exception:
                    continue
        target = None
        for item in selected:
            if item.get("name") == ref_name:
                try:
                    row = int(item.get("row", 0) or 0)
                    col = int(item.get("col", 0) or 0)
                    target = exact_by_rc.get((row, col))
                    if target is None:
                        target = (
                            int(item.get("x", 0)),
                            int(item.get("y", 0)),
                            int(item.get("w", 0)),
                            int(item.get("h", 0)),
                        )
                except Exception:
                    target = None
                break
        if not target:
            target = exact_by_name.get(ref_name)
        if not target:
            continue
        atlas_path = None
        for p in resolve_atlas_candidates(source_name):
            if os.path.isfile(p):
                atlas_path = p
                break
        if not atlas_path:
            for p in resolve_image_candidates(source_name):
                if os.path.isfile(p):
                    atlas_path = p
                    break
        if not atlas_path:
            continue
        try:
            atlas = pygame.image.load(atlas_path).convert_alpha()
            sub = atlas.subsurface(pygame.Rect(*target)).copy()
            if rotation:
                # pygame uses counter-clockwise positive degrees; JSON defines
                # positive rotation as clockwise, so invert the sign here.
                sub = pygame.transform.rotate(sub, -rotation)
            if size:
                sub = pygame.transform.smoothscale(sub, (int(size[0]), int(size[1])))
            _TILESET_CACHE[cache_key] = sub
            return sub
        except Exception:
            continue
    _TILESET_CACHE[cache_key] = None
    return None


def _d(folder_name, size=None):
    if not folder_name:
        return []
    cache_key = (folder_name, size)
    if cache_key in _ANIM_CACHE:
        return _ANIM_CACHE[cache_key]
    atlas_frames = []
    atlas_meta_files = []
    for p in resolve_atlas_candidates(f"{folder_name}_atlas.json"):
        if os.path.isfile(p):
            atlas_meta_files.append(p)
            break
    page_idx = 2
    while True:
        page_found = False
        for p in resolve_atlas_candidates(f"{folder_name}_atlas_p{page_idx:02d}.json"):
            if os.path.isfile(p):
                atlas_meta_files.append(p)
                page_found = True
                break
        if not page_found:
            break
        page_idx += 1
    if atlas_meta_files:
        for meta_path in atlas_meta_files:
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                atlas_name = meta.get("atlas")
                frame_defs = meta.get("frames", [])
                if not atlas_name or not isinstance(frame_defs, list):
                    continue
                atlas_path = None
                for p in resolve_atlas_candidates(atlas_name):
                    if os.path.isfile(p):
                        atlas_path = p
                        break
                if not atlas_path:
                    for p in resolve_image_candidates(atlas_name):
                        if os.path.isfile(p):
                            atlas_path = p
                            break
                if not atlas_path:
                    continue
                atlas_img = pygame.image.load(atlas_path).convert_alpha()
                for fr in frame_defs:
                    try:
                        x = int(fr.get("x", 0))
                        y = int(fr.get("y", 0))
                        w = int(fr.get("w", 0))
                        h = int(fr.get("h", 0))
                        if w <= 0 or h <= 0:
                            continue
                        sub = atlas_img.subsurface(pygame.Rect(x, y, w, h)).copy()
                        if size:
                            sub = pygame.transform.smoothscale(
                                sub, (int(size[0]), int(size[1]))
                            )
                        atlas_frames.append(sub)
                    except Exception:
                        continue
            except Exception:
                continue
        if len(atlas_frames) > MAX_ANIM_FRAMES:
            step = max(1, len(atlas_frames) // MAX_ANIM_FRAMES)
            atlas_frames = atlas_frames[::step][:MAX_ANIM_FRAMES]
        _ANIM_CACHE[cache_key] = atlas_frames
        return atlas_frames
    folder = None
    for p in resolve_folder_candidates(folder_name):
        if os.path.isdir(p):
            folder = p
            break
    if folder is None:
        _ANIM_CACHE[cache_key] = []
        return []
    frames = []
    names = sorted([n for n in os.listdir(folder) if n.lower().endswith(".png")])
    if len(names) > MAX_ANIM_FRAMES:
        step = max(1, len(names) // MAX_ANIM_FRAMES)
        names = names[::step][:MAX_ANIM_FRAMES]
    for name in names:
        path = os.path.join(folder, name)
        try:
            img = pygame.image.load(path).convert_alpha()
            if size:
                img = pygame.transform.smoothscale(img, (int(size[0]), int(size[1])))
            frames.append(img)
        except Exception:
            continue
    _ANIM_CACHE[cache_key] = frames
    return frames


def _e(folder_name, size=None, fps=12):
    frames = _d(folder_name, size)
    if not frames:
        return None
    tick = pygame.time.get_ticks() / 1000.0
    idx = int(tick * max(1, fps)) % len(frames)
    return frames[idx]


def _f(image_name):
    if not image_name:
        return None
    cands = resolve_image_candidates(image_name)
    for p in cands:
        if os.path.isfile(p):
            return p
    p2 = os.path.join(_CLIPS_DIR, image_name.replace("/", os.sep).replace("\\", os.sep))
    if os.path.isfile(p2):
        return p2
    return None


def _g(atlas_cfg):
    if not isinstance(atlas_cfg, dict):
        return []
    image_name = atlas_cfg.get("image")
    fw = int(atlas_cfg.get("frame_w", 0) or 0)
    fh = int(atlas_cfg.get("frame_h", 0) or 0)
    max_frames = int(atlas_cfg.get("frames", 0) or 0)
    if not image_name or fw <= 0 or fh <= 0:
        return []
    key = (image_name, fw, fh, max_frames)
    if key in _SPELL_ATLAS_CACHE:
        return _SPELL_ATLAS_CACHE[key]
    path = _f(image_name)
    if not path:
        _SPELL_ATLAS_CACHE[key] = []
        return []
    try:
        atlas = pygame.image.load(path).convert_alpha()
    except Exception:
        _SPELL_ATLAS_CACHE[key] = []
        return []
    aw, ah = (atlas.get_width(), atlas.get_height())
    cols = max(1, aw // fw)
    rows = max(1, ah // fh)
    out = []
    for r in range(rows):
        for c in range(cols):
            if max_frames > 0 and len(out) >= max_frames:
                break
            x = c * fw
            y = r * fh
            if x + fw <= aw and y + fh <= ah:
                out.append(atlas.subsurface(pygame.Rect(x, y, fw, fh)).copy())
        if max_frames > 0 and len(out) >= max_frames:
            break
    _SPELL_ATLAS_CACHE[key] = out
    return out


def _h(game, screen, cam_px, cam_py, tile_w, tile_h):
    effects = list(getattr(game, "active_spell_effects", []) or [])
    if not effects:
        return
    now = time.time()
    for ef in effects:
        spell = ef.get("spell", {}) or {}
        kind = ef.get("kind")
        if kind == "projectile":
            cfg = spell.get("atlas_projectile", {})
            frames = _g(cfg)
            if not frames:
                continue
            start = float(ef.get("start", now))
            dur = max(0.01, float(ef.get("travel_sec", 0.2)))
            t = max(0.0, min(1.0, (now - start) / dur))
            px = (
                float(ef.get("sx", 0))
                + (float(ef.get("tx", 0)) - float(ef.get("sx", 0))) * t
            )
            py = (
                float(ef.get("sy", 0))
                + (float(ef.get("ty", 0)) - float(ef.get("sy", 0))) * t
            )
            fps = max(1, int(cfg.get("fps", 16)))
            idx = int((now - start) * fps) % len(frames)
            fr = frames[idx]
            size = int(cfg.get("size", int(tile_w * 0.85)))
            if size > 0 and (fr.get_width() != size or fr.get_height() != size):
                fr = pygame.transform.smoothscale(fr, (size, size))
            dx = int(px * tile_w - cam_px + (tile_w - fr.get_width()) / 2)
            dy = int(py * tile_h - cam_py + (tile_h - fr.get_height()) / 2)
            screen.blit(fr, (dx, dy))
        elif kind == "impact":
            cfg = spell.get("atlas_impact", spell.get("atlas_beneficial", {}))
            frames = _g(cfg)
            if not frames:
                continue
            start = float(ef.get("start", now))
            life = max(0.01, float(ef.get("life_sec", 0.35)))
            p = max(0.0, min(1.0, (now - start) / life))
            idx = min(len(frames) - 1, int(p * (len(frames) - 1)))
            fr = frames[idx]
            size = int(cfg.get("size", int(tile_w * 1.05)))
            if size > 0 and (fr.get_width() != size or fr.get_height() != size):
                fr = pygame.transform.smoothscale(fr, (size, size))
            x = float(ef.get("x", 0))
            y = float(ef.get("y", 0))
            dx = int(x * tile_w - cam_px + (tile_w - fr.get_width()) / 2)
            dy = int(y * tile_h - cam_py + (tile_h - fr.get_height()) / 2)
            screen.blit(fr, (dx, dy))


def _i(game, ent):
    if ent.eid == "monst3r":
        return getattr(game, "monst3r_anim_state", "move")
    if ent.eid == "wisadel":
        return getattr(game, "wisadel_anim_state", "move")
    state = str(getattr(ent, "anim_state", "move") or "move")
    until = float(getattr(ent, "anim_until", 0.0) or 0.0)
    if state != "move" and time.time() <= until:
        return state
    ent.anim_state = "move"
    ent.anim_until = 0.0
    return "move"


def _j(game, ent, ent_def, size):
    render_mode = ent_def.get("render_mode", "static")
    if render_mode == "animated":
        state = _i(game, ent)
        fps = int(ent_def.get("anim_fps", 12) or 12)
        state_key = f"anim_{state}"
        if state not in ("move", "idle") and ent_def.get(state_key):
            img = _e(ent_def.get(state_key), size=size, fps=fps)
            if img is not None:
                return img
        if state == "skill3" and ent_def.get("anim_skill3"):
            img = _e(ent_def.get("anim_skill3"), size=size, fps=fps)
            if img is not None:
                return img
        if ent_def.get("anim_move"):
            img = _e(ent_def.get("anim_move"), size=size, fps=fps)
            if img is not None:
                return img
    return _b(ent_def.get("image"), size)


def _k(game, npc_id, ent_def, size):
    npc_key = str(npc_id or "").strip()
    npc_key_l = npc_key.lower()
    if ent_def.get("render_mode") == "animated":
        fps = int(ent_def.get("anim_fps", 12) or 12)
        for anim_key in ("anim_move", "anim_skill3"):
            folder = ent_def.get(anim_key)
            if folder:
                img = _e(folder, size=size, fps=fps)
                if img is not None:
                    return img
    img = _b(ent_def.get("image"), size)
    if img is not None:
        return img
    fallback = _DIALOG_NPC_FALLBACK_IMAGE.get(
        npc_key
    ) or _DIALOG_NPC_FALLBACK_IMAGE.get(npc_key_l)
    if fallback:
        img = _b(fallback, size)
        if img is not None:
            return img
    for ext in (".png", ".webp", ".jpg", ".jpeg"):
        img = _b(f"{npc_key}_nobg{ext}", size)
        if img is None and npc_key_l and (npc_key_l != npc_key):
            img = _b(f"{npc_key_l}_nobg{ext}", size)
        if img is not None:
            return img
    for name in (npc_key, npc_key_l):
        if not name:
            continue
        img = _b(name, size)
        if img is not None:
            return img
    return None


def _l():
    t = pygame.time.get_ticks() / 500.0
    s = (math.sin(t) + 1.0) / 2.0
    intensity = 140 + int(115 * s)
    return (intensity, intensity, intensity)


def _m(bt):
    base_bt = blocktypes.get(bt, {}).get("base")
    if base_bt == "01" or bt == "01":
        return (42, 88, 42)
    if bt == "02":
        return (60, 60, 60)
    if bt == "04":
        return (200, 160, 60)
    return (160, 160, 80)


def _n(game):
    counts = {}
    for row in getattr(game.map, "grid", []):
        for bt in row:
            counts[bt] = counts.get(bt, 0) + 1
    if not counts:
        return (30, 50, 30)
    top_block = max(counts.items(), key=lambda kv: kv[1])[0]
    base = _m(top_block)
    return (
        min(255, int(base[0] * 0.9 + 12)),
        min(255, int(base[1] * 0.9 + 12)),
        min(255, int(base[2] * 0.9 + 12)),
    )


def _o(screen, center_x, center_y, outer_r, fill_color, edge_color):
    inner_r = max(2, int(outer_r * 0.45))
    points = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        radius = outer_r if i % 2 == 0 else inner_r
        points.append(
            (center_x + math.cos(ang) * radius, center_y + math.sin(ang) * radius)
        )
    pygame.draw.polygon(screen, fill_color, points)
    pygame.draw.polygon(screen, edge_color, points, 1)


def _p(game, screen, cam_px, cam_py, view_w_px, view_h_px, mission_area_targets=None):
    map_w = max(1, int(getattr(game.map, "w", 1)))
    map_h = max(1, int(getattr(game.map, "h", 1)))
    mini_w = max(120, screen.get_width() // 4)
    mini_h = max(120, screen.get_height() // 4)
    mini_x = 10
    mini_y = 10
    mini_rect = pygame.Rect(mini_x, mini_y, mini_w, mini_h)
    bg = pygame.Surface((mini_w, mini_h), pygame.SRCALPHA)
    bg.fill((*_n(game), 220))
    screen.blit(bg, (mini_x, mini_y))
    pygame.draw.rect(screen, (190, 210, 235), mini_rect, 2)
    scale_x = mini_w / map_w
    scale_y = mini_h / map_h
    for area in mission_area_targets or []:
        try:
            x1, y1, x2, y2, typ = area
            left = min(int(x1), int(x2))
            right = max(int(x1), int(x2))
            top = min(int(y1), int(y2))
            bottom = max(int(y1), int(y2))
        except Exception:
            continue
        color = (255, 235, 120)
        fill_alpha = 75
        if typ in {"UD", "UPLOAD_DATA"}:
            color = (210, 255, 235)
            fill_alpha = 65
        rect_x = mini_x + int(left * scale_x)
        rect_y = mini_y + int(top * scale_y)
        rect_w = max(2, int((right - left + 1) * scale_x))
        rect_h = max(2, int((bottom - top + 1) * scale_y))
        fill = pygame.Surface((rect_w, rect_h), pygame.SRCALPHA)
        fill.fill((*color, fill_alpha))
        screen.blit(fill, (rect_x, rect_y))
        pygame.draw.rect(screen, color, pygame.Rect(rect_x, rect_y, rect_w, rect_h), 2)
    for p in getattr(game.map, "portals", []) or []:
        px = p.get("x")
        py = p.get("y")
        if px is None or py is None:
            continue
        dot_x = mini_x + int((px + 0.5) * scale_x)
        dot_y = mini_y + int((py + 0.5) * scale_y)
        pygame.draw.circle(
            screen,
            (248, 222, 90),
            (dot_x, dot_y),
            max(2, int(min(scale_x, scale_y) * 0.35)),
        )
    player_x = mini_x + int((game.player.x + 0.5) * scale_x)
    player_y = mini_y + int((game.player.y + 0.5) * scale_y)
    pygame.draw.circle(
        screen,
        (50, 120, 255),
        (player_x, player_y),
        max(3, int(min(scale_x, scale_y) * 0.45)),
    )
    view_x = mini_x + int(cam_px / max(1, TILE_SIZE) * scale_x)
    view_y = mini_y + int(cam_py / max(1, TILE_SIZE) * scale_y)
    view_w = max(1, int(view_w_px / max(1, TILE_SIZE) * scale_x))
    view_h = max(1, int(view_h_px / max(1, TILE_SIZE) * scale_y))
    pygame.draw.rect(screen, (0, 0, 0), pygame.Rect(view_x, view_y, view_w, view_h), 2)
    return mini_rect


def _q(size, bold=False):
    for name in (
        "Microsoft JhengHei",
        "Microsoft YaHei",
        "MingLiU",
        "Noto Sans CJK TC",
        "Noto Sans CJK SC",
    ):
        try:
            matched = pygame.font.match_font(name)
            if matched:
                return pygame.font.Font(matched, size)
        except Exception:
            pass
    return pygame.font.SysFont("consolas", size, bold=bold)


def _r(screen, font, text, color, outline_color, pos, thickness=1):
    x, y = pos
    if outline_color[0] + outline_color[1] + outline_color[2] >= 540:
        outline_color = (8, 12, 20)
    eff_thickness = max(2, int(thickness))
    base = font.render(text, True, color)
    outline = font.render(text, True, outline_color)
    shadow = font.render(text, True, (0, 0, 0))
    shadow.set_alpha(120)
    screen.blit(shadow, (x + 1, y + 2))
    for ox in range(-eff_thickness, eff_thickness + 1):
        for oy in range(-eff_thickness, eff_thickness + 1):
            if ox == 0 and oy == 0:
                continue
            screen.blit(outline, (x + ox, y + oy))
    screen.blit(base, (x, y))


def _s(screen, rect, selected=False):
    fill_alpha = 170 if selected else 120
    fill = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    fill.fill((7, 14, 26, fill_alpha))
    screen.blit(fill, rect.topleft)
    border = _l() if selected else (120, 170, 205)
    width = 2 if selected else 1
    pygame.draw.rect(screen, border, rect, width, border_radius=4)


def _t(font, text, max_w):
    if font.size(text)[0] <= max_w:
        return text
    ell = "..."
    s = text
    while s and font.size(s + ell)[0] > max_w:
        s = s[:-1]
    return s + ell if s else ell


def _u(game, name):
    if hasattr(game, "display_item_name"):
        disp = game.display_item_name(name)
        if disp and disp != name:
            return disp
    key = f"item.{name}"
    label = tr(game.lang, key)
    return name if label == key else label


def _v(game, name):
    if hasattr(game, "display_spell_name"):
        disp = game.display_spell_name(name)
        if disp and disp != name:
            return disp
    key = f"spell.{name}"
    label = tr(game.lang, key)
    return name if label == key else label


def _w(game, slot):
    key = f"label.{slot}"
    label = tr(game.lang, key)
    return slot if label == key else label


def _x(game, category):
    if category == "item":
        key = "item.cat.item"
    else:
        key = f"shop.cat.{category}"
    label = tr(game.lang, key)
    return category if label == key else label


def _y(game, label):
    mode = getattr(game, "ui_mode", None)
    if label == "item":
        return mode in ("item", "level_skipper")
    if label == "hotbar":
        return mode == "hotbar"
    if label == "equipments":
        return mode in ("equip_root", "equip", "equip_category")
    if label == "team":
        return mode in ("team", "team_equip_root", "team_equip", "team_equip_category")
    if label == "tutorial":
        return False
    if label == "objective":
        return mode == "objective"
    if label == "story":
        return mode == "story"
    if label == "map":
        return mode == "map"
    if label == "skill_tree":
        return mode == "skill_tree"
    if label == "save":
        return mode == "save"
    if label == "leave":
        return mode == "leave_confirm"
    return False


def _esc_label(game, opt):
    return tr(game.lang, f"esc.{opt}")


def draw_main_menu(screen, selected, lang="zh"):
    pygame.draw.rect(screen, (70, 78, 86), screen.get_rect())
    font = _q(48, bold=True)
    font2 = _q(32)
    font3 = _q(24)
    title = font.render("Project: IL2D", True, (255, 255, 255))
    title_y = screen.get_height() // 2 - 140
    screen.blit(title, (screen.get_width() // 2 - title.get_width() // 2, title_y))
    opts = ["new_game", "continue", "setting", "leave", "credits"]
    total_height = len(opts) * 44
    start_y = screen.get_height() // 2 - total_height // 2 + 40
    for i, opt in enumerate(opts):
        color = (255, 255, 0) if i == selected else (200, 200, 200)
        surf = font2.render(tr(lang, f"menu.{opt}"), True, color)
        x = screen.get_width() // 2 - surf.get_width() // 2
        y = start_y + i * 44
        screen.blit(surf, (x, y))
        if i == selected:
            rect = pygame.Rect(
                x - 12, y - 4, surf.get_width() + 24, surf.get_height() + 8
            )
            pygame.draw.rect(screen, _l(), rect, 2, border_radius=6)
    credits = font3.render("2026 by twjui", True, (120, 120, 120))
    screen.blit(
        credits,
        (screen.get_width() // 2 - credits.get_width() // 2, screen.get_height() - 36),
    )


def draw_continue_menu(screen, slots, selected, lang="zh"):
    pygame.draw.rect(screen, (70, 78, 86), screen.get_rect())
    font = _q(36, bold=True)
    font2 = _q(22)
    title = font.render(tr(lang, "menu.continue"), True, (255, 255, 255))
    screen.blit(title, (screen.get_width() // 2 - title.get_width() // 2, 60))
    if not slots:
        hint = font2.render(tr(lang, "continue.empty"), True, (200, 200, 200))
        screen.blit(hint, (screen.get_width() // 2 - hint.get_width() // 2, 140))
        return
    start_y = 140
    for i, slot in enumerate(slots):
        status = tr(lang, f"continue.{slot['status']}")
        label = f"{tr(lang,'continue.slot',slot=slot.get('slot',i+1))} - {status}"
        color = (255, 255, 0) if i == selected else (220, 220, 220)
        surf = font2.render(label, True, color)
        x = screen.get_width() // 2 - surf.get_width() // 2
        y = start_y + i * (font2.get_height() + 12)
        screen.blit(surf, (x, y))
        if i == selected:
            rect = pygame.Rect(
                x - 12, y - 4, surf.get_width() + 24, surf.get_height() + 8
            )
            pygame.draw.rect(screen, _l(), rect, 2, border_radius=6)
    hint = font2.render(tr(lang, "continue.hint"), True, (180, 180, 180))
    screen.blit(
        hint,
        (screen.get_width() // 2 - hint.get_width() // 2, screen.get_height() - 40),
    )


def draw_dev_menu(screen, ctx):
    lang = getattr(ctx.get("game", None), "lang", "zh")
    panel_w = screen.get_width() * 2 // 3
    panel_h = screen.get_height() * 2 // 3
    panel = pygame.Rect(
        screen.get_width() // 2 - panel_w // 2,
        screen.get_height() // 2 - panel_h // 2,
        panel_w,
        panel_h,
    )
    bg = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
    bg.fill((10, 12, 16, 220))
    screen.blit(bg, panel.topleft)
    pygame.draw.rect(screen, (220, 220, 220), panel, 2)
    font = _q(22, bold=True)
    font2 = _q(18)
    title = font.render(tr(lang, "dev.title"), True, (255, 255, 255))
    screen.blit(title, (panel.x + 16, panel.y + 12))
    if ctx.get("dev_menu_target") == "story_skip":
        options = ctx["game"].get_dev_story_skip_options()
        if not options:
            empty = font2.render(tr(lang, "dev.story_skip_empty"), True, (220, 160, 145))
            screen.blit(empty, (panel.x + 24, panel.y + 64))
            return
        selected = int(ctx.get("dev_story_selected", 0) or 0) % len(options)
        per_page = 9
        page = selected // per_page
        start = page * per_page
        end = min(len(options), start + per_page)
        subtitle = font2.render(
            tr(lang, "dev.story_skip_title", page=page + 1, pages=(len(options) + 8) // 9),
            True,
            (205, 225, 238),
        )
        screen.blit(subtitle, (panel.x + 24, panel.y + 54))
        y = panel.y + 92
        for index in range(start, end):
            row = options[index]
            active = index == selected
            rect = pygame.Rect(panel.x + 20, y - 3, panel.width - 40, font2.get_height() + 8)
            if active:
                pygame.draw.rect(screen, (54, 67, 73), rect, border_radius=5)
                pygame.draw.rect(screen, (235, 213, 116), rect, 2, border_radius=5)
            label = f"{row.get('number')}  {row.get('title', '')}"
            surf = font2.render(label, True, (255, 241, 170) if active else (205, 210, 215))
            screen.blit(surf, (rect.x + 10, y))
            y += font2.get_height() + 11
        hint_font = _q(13)
        hint_text = _t(hint_font, tr(lang, "dev.story_skip_hint"), panel.width - 48)
        hint = hint_font.render(hint_text, True, (170, 190, 205))
        screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 34))
        return
    opts = [
        "pre_dev_set",
        "max_hp",
        "max_mp",
        "add_money",
        "add_skipper",
        "get_dev_set",
        "skip_story_mission",
        "skip_to_stage_5",
        "replay_opening",
        "exit",
    ]
    labels = {
        "pre_dev_set": tr(lang, "dev.pre_dev_set"),
        "max_hp": tr(lang, "dev.max_hp"),
        "max_mp": tr(lang, "dev.max_mp"),
        "add_money": tr(lang, "dev.add_money"),
        "add_skipper": tr(lang, "dev.add_skipper"),
        "get_dev_set": tr(lang, "dev.get_dev_set"),
        "skip_story_mission": tr(lang, "dev.skip_story_mission"),
        "skip_to_stage_5": tr(lang, "dev.skip_to_stage_5"),
        "replay_opening": tr(lang, "dev.replay_opening"),
        "exit": tr(lang, "dev.exit"),
    }
    y = panel.y + 60
    for i, key in enumerate(opts):
        color = (255, 255, 0) if i == ctx["dev_menu_selected"] else (200, 200, 200)
        surf = font2.render(labels[key], True, color)
        rect = pygame.Rect(
            panel.x + 16, y - 4, panel.width - 32, font2.get_height() + 8
        )
        if i == ctx["dev_menu_selected"]:
            pygame.draw.rect(screen, _l(), rect, 2, border_radius=6)
        screen.blit(surf, (panel.x + 24, y))
        y += font2.get_height() + 12
    if ctx["dev_menu_target"]:
        prompt = f"{tr(lang,'dev.input_prefix')} {ctx['dev_menu_target']}: {ctx['dev_menu_input']}"
        surf = font2.render(prompt, True, (230, 230, 230))
        screen.blit(surf, (panel.x + 16, panel.bottom - 40))


def draw_settings_menu(screen, selected, sub_mode, lang_selected, lang="zh"):
    pygame.draw.rect(screen, (70, 78, 86), screen.get_rect())
    font = _q(32, bold=True)
    font2 = _q(22)
    title = font.render(tr(lang, "menu.setting"), True, (255, 255, 255))
    screen.blit(title, (screen.get_width() // 2 - title.get_width() // 2, 40))
    opts = ["setting.language", "setting.back"]
    start_y = 120
    for i, key in enumerate(opts):
        color = (255, 255, 0) if i == selected else (200, 200, 200)
        label = tr(lang, key)
        surf = font2.render(label, True, color)
        x = screen.get_width() // 2 - surf.get_width() // 2
        y = start_y + i * 40
        screen.blit(surf, (x, y))
        if i == selected:
            rect = pygame.Rect(
                x - 12, y - 4, surf.get_width() + 24, surf.get_height() + 8
            )
            pygame.draw.rect(screen, _l(), rect, 2, border_radius=6)
    if sub_mode == "language":
        box_w = 320
        box_h = 140
        box = pygame.Rect(
            screen.get_width() // 2 - box_w // 2,
            screen.get_height() // 2 - box_h // 2,
            box_w,
            box_h,
        )
        pygame.draw.rect(screen, (20, 24, 30), box)
        pygame.draw.rect(screen, (220, 220, 220), box, 2)
        langs = [("zh", tr(lang, "lang.zh")), ("en", tr(lang, "lang.en"))]
        for i, (_, label) in enumerate(langs):
            color = (255, 255, 0) if i == lang_selected else (220, 220, 220)
            surf = font2.render(label, True, color)
            x = box.x + 24
            y = box.y + 24 + i * 36
            screen.blit(surf, (x, y))
            if i == lang_selected:
                rect = pygame.Rect(
                    x - 8, y - 4, surf.get_width() + 16, surf.get_height() + 8
                )
                pygame.draw.rect(screen, _l(), rect, 2, border_radius=6)


def draw_esc_menu(screen, selected, game=None):
    font = _q(18, bold=True)
    font2 = _q(16, bold=True)
    opts = ESC_MENU_OPTIONS
    screen.fill((14, 26, 48))
    menu_w = screen.get_width() // 4
    menu_h = screen.get_height()
    x = 0
    y = 0
    left_rect = pygame.Rect(x, y, menu_w, menu_h)
    pygame.draw.rect(screen, (12, 42, 70), left_rect)
    pygame.draw.rect(screen, (190, 230, 255), left_rect, 2)
    item_h = font.get_height() + 10
    for i, opt in enumerate(opts):
        is_selected = i == selected
        is_entered = bool(game is not None and is_selected and _y(game, opt))
        color = (
            (230, 230, 230)
            if is_entered
            else (255, 255, 0) if is_selected else (245, 245, 245)
        )
        label = _t(font, _esc_label(game, opt), menu_w - 34)
        item_rect = pygame.Rect(x + 12, y + 20 + i * item_h, menu_w - 24, item_h)
        if is_selected:
            if is_entered:
                pygame.draw.rect(screen, (55, 55, 55), item_rect, border_radius=4)
                pygame.draw.rect(screen, (165, 165, 165), item_rect, 2, border_radius=4)
            else:
                pygame.draw.rect(screen, (255, 224, 60), item_rect, 2, border_radius=4)
        else:
            pygame.draw.rect(screen, (90, 140, 170), item_rect, 1, border_radius=4)
        txt_x = item_rect.x + 10
        txt_y = item_rect.y + 2
        _r(screen, font, label, color, (0, 0, 0), (txt_x, txt_y), thickness=2)
    right_x = menu_w
    right_w = screen.get_width() - menu_w
    right_h = screen.get_height()
    panel = pygame.Rect(right_x, y, right_w, right_h)
    pygame.draw.rect(screen, (8, 36, 62), panel)
    pygame.draw.rect(screen, (190, 230, 255), panel, 2)
    if game is None:
        return
    header_h = 72
    header_rect = pygame.Rect(panel.x + 8, panel.y + 8, panel.width - 16, header_h)
    pygame.draw.rect(screen, (6, 28, 48), header_rect)
    pygame.draw.rect(screen, (200, 240, 255), header_rect, 2)
    title = opts[selected]
    title_surf = font.render(_esc_label(game, title), True, (255, 255, 255))
    screen.blit(title_surf, (header_rect.x + 12, header_rect.y + 10))
    content_rect = pygame.Rect(
        panel.x + 8,
        header_rect.bottom + 8,
        panel.width - 16,
        panel.height - header_h - 24 - 64,
    )
    pygame.draw.rect(screen, (8, 32, 56), content_rect)
    pygame.draw.rect(screen, (200, 240, 255), content_rect, 2)
    if game is not None:
        name = getattr(game, "player_name", "player")
        hp = f"HP {game.player.hp}/{game.player.max_hp}"
        mp = f"MP {game.player.mp}/{game.player.max_mp}"
        atk = f"ATK {game.player.attack}"
        defence = f"DEF {game.player.defence}%"
        lv = f"LV {game.player_level}"
        exp = f"EXP {game.player_exp}/{game.exp_to_next_level()}"
        sp = f"SP {game.player_skill_points}"
        rbx = f"RBX {game.money}"
        name_surf = font.render(name, True, (255, 255, 255))
        line1 = f"{hp}   {mp}   {atk}   {defence}"
        line2 = f"{lv}   {exp}   {sp}   {rbx}"
        line1_surf = font2.render(line1, True, (255, 235, 210))
        line2_surf = font2.render(line2, True, (210, 235, 255))
        right_x = header_rect.right - 12
        _r(
            screen,
            font,
            name,
            (255, 255, 255),
            (0, 0, 0),
            (right_x - name_surf.get_width(), header_rect.y + 10),
        )
        _r(
            screen,
            font2,
            line1,
            (255, 235, 210),
            (255, 255, 255),
            (right_x - line1_surf.get_width(), header_rect.y + 32),
        )
        _r(
            screen,
            font2,
            line2,
            (210, 235, 255),
            (255, 255, 255),
            (right_x - line2_surf.get_width(), header_rect.y + 48),
        )
    if game.ui_mode in (
        "save",
        "equip_root",
        "equip",
        "equip_category",
        "item",
        "hotbar",
        "team",
        "team_equip_root",
        "team_equip",
        "team_equip_category",
        "map",
        "objective",
        "story",
        "skill_tree",
        "leave_confirm",
        "level_skipper",
    ):
        draw_menu_detail(screen, content_rect, game)
    else:
        label = opts[selected]
        if label in ("item", "hotbar", "equipments", "map", "objective", "story"):
            _z(screen, content_rect, game, label)
        else:
            draw_menu_preview(screen, content_rect, game, selected)


def _z(screen, panel, game, label):
    old_mode = getattr(game, "ui_mode", None)
    old_stage = getattr(game, "hotbar_stage", "grid")
    if label == "equipments":
        game.ui_mode = "equip"
    else:
        game.ui_mode = label
    if label == "hotbar":
        game.hotbar_stage = "grid"
    draw_menu_detail(screen, panel, game)
    game.ui_mode = old_mode
    game.hotbar_stage = old_stage


def draw_menu_preview(screen, panel, game, selected):
    font = _q(16)
    opts = ESC_MENU_OPTIONS
    label = opts[selected]
    lines = []
    if label == "item":
        for name, count in list(game.inventory.items()):
            if count <= 0:
                continue
            lines.append(f"{_u(game,name)} x{count}")
    elif label == "hotbar":
        active_label = (
            tr(game.lang, "hotbar.item")
            if game.active_hotbar == "item"
            else tr(game.lang, "hotbar.magic")
        )
        lines.append(f"{tr(game.lang,'hotbar.active')}: {active_label}")
        slots = (
            game.item_hotbar_slots
            if game.active_hotbar == "item"
            else game.magic_hotbar_slots
        )
        for i, v in enumerate(slots):
            if not v:
                continue
            key = i + 1 if i < 9 else 0
            name = _u(game, v) if game.active_hotbar == "item" else _v(game, v)
            lines.append(f"{key}: {name}")
    elif label == "equipments":
        lines.append(tr(game.lang, "preview.current"))
        shown = 0
        for slot in game.get_equip_categories():
            if shown >= 3:
                break
            equipped = game.equipment.get(slot)
            equip_label = (
                _u(game, equipped) if equipped else tr(game.lang, "label.none")
            )
            lines.append(f"{_w(game,slot)}: {equip_label}")
            shown += 1
    elif label == "team":
        lines.append(tr(game.lang, "preview.team"))
        members = getattr(game, "team_members", [])
        if not members:
            lines.append(tr(game.lang, "team.none"))
        else:
            for m in members[:6]:
                lines.append(m)
    elif label == "tutorial":
        lines.append(tr(game.lang, "preview.tutorial"))
        lines.append(tr(game.lang, "preview.tutorial_desc"))
    elif label == "map":
        lines.append(tr(game.lang, "preview.map"))
        lines.append(tr(game.lang, "preview.map_desc"))
    elif label == "objective":
        lines.append(tr(game.lang, "preview.objectives"))
        lines.extend(game.objectives[:4])
    elif label == "story":
        lines.append(tr(game.lang, "preview.story"))
        rows = game.get_story_timeline_rows() if hasattr(game, "get_story_timeline_rows") else []
        lines.append(
            tr(game.lang, "preview.story_nodes", count=len(rows))
            if rows
            else tr(game.lang, "preview.story_empty")
        )
    elif label == "skill_tree":
        lines.append(tr(game.lang, "preview.skill_tree"))
        lines.append(f"{tr(game.lang,'label.sp')} {game.player_skill_points}")
    elif label == "save":
        lines.append(tr(game.lang, "preview.save"))
        if game.last_saved:
            lines.append(f"Last slot: {game.last_save_slot}")
    elif label == "leave":
        lines.append(tr(game.lang, "preview.leave"))
    y = panel.y + 48
    body = pygame.Surface((panel.width - 24, panel.height - 56), pygame.SRCALPHA)
    body.fill((6, 14, 26, 105))
    screen.blit(body, (panel.x + 12, panel.y + 40))
    if label == "item":
        col_w = (panel.width - 44) // 2
        row_h = font.get_height() + 6
        max_rows = max(1, (panel.height - 70) // row_h)
        shown = 0
        for i, line in enumerate(lines):
            row = i // 2
            if row >= max_rows:
                break
            col = i % 2
            x = panel.x + 20 + col * (col_w + 8)
            yy = y + row * row_h
            line = _t(font, line, col_w - 4)
            _r(screen, font, line, (235, 235, 235), (0, 0, 0), (x, yy))
            shown += 1
        return
    for line in lines:
        line = _t(font, line, panel.width - 36)
        _r(screen, font, line, (235, 235, 235), (0, 0, 0), (panel.x + 20, y))
        y += font.get_height() + 6


def draw_menu_detail(screen, panel, game):
    font = _q(16)
    y = panel.y + 48
    body = pygame.Surface((panel.width - 24, panel.height - 56), pygame.SRCALPHA)
    body.fill((6, 14, 26, 110))
    screen.blit(body, (panel.x + 12, panel.y + 40))
    if game.ui_mode == "map":
        _aa(screen, panel, game, font)
        return
    if game.ui_mode == "story":
        _draw_story_timeline_detail(screen, panel, game, font)
        return
    if game.ui_mode == "item":
        categories = (
            game.get_item_categories()
            if hasattr(game, "get_item_categories")
            else ["item", "gift", "equipment", "special"]
        )
        current_category = getattr(game, "item_category", "item")
        focus = getattr(game, "item_focus", "tabs")
        if focus not in ("tabs", "items"):
            focus = "tabs"
        if current_category not in categories:
            current_category = "item"
            game.item_category = current_category
        tab_h = font.get_height() + 8
        tab_gap = 6
        tab_w = max(
            80,
            (panel.width - 32 - (len(categories) - 1) * tab_gap)
            // max(1, len(categories)),
        )
        tab_y = y
        for i, cat in enumerate(categories):
            rx = panel.x + 16 + i * (tab_w + tab_gap)
            rect = pygame.Rect(rx, tab_y - 2, tab_w, tab_h)
            is_selected = cat == current_category
            tab_active = is_selected and focus == "tabs"
            _s(screen, rect, selected=tab_active)
            if is_selected and focus == "items":
                pygame.draw.rect(screen, (55, 55, 55), rect, border_radius=4)
                pygame.draw.rect(screen, (165, 165, 165), rect, 2, border_radius=4)
            label = _t(font, _x(game, cat), tab_w - 10)
            color = (255, 247, 170) if tab_active else (230, 230, 230)
            _r(screen, font, label, color, (0, 0, 0), (rx + 6, tab_y), thickness=2)
        y += tab_h + 10
        items = game.get_item_list()
        if not items:
            _r(
                screen,
                font,
                tr(game.lang, "msg.no_items"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, y),
            )
            return
        selected = game.item_selected % len(items)
        row_h = font.get_height() + 8
        col_w = (panel.width - 40) // 2
        max_rows = max(1, (panel.bottom - y - 10) // row_h)
        per_page = max_rows * 2
        page = selected // per_page
        start = page * per_page
        end = min(len(items), start + per_page)
        show = items[start:end]
        for i, name in enumerate(show):
            count = game.inventory.get(name, 0)
            line = f"{_u(game,name)} x{count}"
            abs_i = start + i
            row = i // 2
            col = i % 2
            rx = panel.x + 16 + col * (col_w + 8)
            ry = y + row * row_h
            rect = pygame.Rect(rx, ry - 2, col_w, font.get_height() + 6)
            item_active = abs_i == selected and focus == "items"
            _s(screen, rect, selected=item_active)
            color = (255, 247, 170) if item_active else (230, 230, 230)
            _r(
                screen,
                font,
                _t(font, line, col_w - 10),
                color,
                (0, 0, 0),
                (rx + 6, ry),
                thickness=2,
            )
    elif game.ui_mode == "hotbar":
        mode = getattr(game, "hotbar_mode", "item")
        stage = getattr(game, "hotbar_stage", "grid")
        if stage not in ("grid", "pick"):
            stage = "grid"
        slot_sel = max(0, min(9, int(getattr(game, "hotbar_slot_selected", 0))))
        left_w = (panel.width - 40) // 2
        right_x = panel.x + 24 + left_w
        head_y = y
        _r(
            screen,
            font,
            tr(game.lang, "hotbar.item"),
            (255, 247, 170) if mode == "item" else (230, 230, 230),
            (0, 0, 0),
            (panel.x + 20, head_y),
            thickness=2,
        )
        _r(
            screen,
            font,
            tr(game.lang, "hotbar.magic"),
            (255, 247, 170) if mode == "magic" else (230, 230, 230),
            (0, 0, 0),
            (right_x + 4, head_y),
            thickness=2,
        )
        y += font.get_height() + 8
        rows = list(range(10))
        row_h = font.get_height() + 8
        for i in rows:
            key = i + 1 if i < 9 else 0
            ly = y
            left_rect = pygame.Rect(panel.x + 16, ly - 2, left_w, font.get_height() + 6)
            right_rect = pygame.Rect(right_x, ly - 2, left_w, font.get_height() + 6)
            left_active = i == slot_sel and mode == "item"
            right_active = i == slot_sel and mode == "magic"
            _s(screen, left_rect, selected=left_active)
            _s(screen, right_rect, selected=right_active)
            if stage == "pick" and i == slot_sel:
                entered_rect = left_rect if mode == "item" else right_rect
                pygame.draw.rect(screen, (55, 55, 55), entered_rect, border_radius=4)
                pygame.draw.rect(
                    screen, (165, 165, 165), entered_rect, 2, border_radius=4
                )
            item_name = game.item_hotbar_slots[i]
            magic_name = game.magic_hotbar_slots[i]
            left_txt = f"{key}: {(_u(game,item_name)if item_name else'-')}"
            right_txt = f"{key}: {(_v(game,magic_name)if magic_name else'-')}"
            left_color = (
                (230, 230, 230)
                if stage == "pick" and i == slot_sel and (mode == "item")
                else (255, 247, 170) if left_active else (230, 230, 230)
            )
            right_color = (
                (230, 230, 230)
                if stage == "pick" and i == slot_sel and (mode == "magic")
                else (255, 247, 170) if right_active else (230, 230, 230)
            )
            _r(
                screen,
                font,
                _t(font, left_txt, left_w - 10),
                left_color,
                (0, 0, 0),
                (left_rect.x + 6, ly),
                thickness=2,
            )
            _r(
                screen,
                font,
                _t(font, right_txt, left_w - 10),
                right_color,
                (0, 0, 0),
                (right_rect.x + 6, ly),
                thickness=2,
            )
            y += row_h
        if stage == "grid":
            hint = "W/S: row  A/D: item/magic  Enter: choose  Del: clear"
            _r(
                screen,
                font,
                hint,
                (200, 200, 200),
                (255, 255, 255),
                (panel.x + 20, panel.bottom - 28),
            )
            return
        src = (
            game.get_item_list()
            if mode == "item"
            else [sp.get("name") for sp in game.get_unlocked_spells()]
        )
        picker_top = min(panel.bottom - 130, y + 8)
        title = f"Assign -> {('ITEM'if mode=='item'else'MAGIC')} [{(slot_sel+1 if slot_sel<9 else 0)}]"
        _r(
            screen,
            font,
            title,
            (230, 230, 230),
            (255, 255, 255),
            (panel.x + 20, picker_top),
        )
        picker_y = picker_top + font.get_height() + 8
        if not src:
            _r(
                screen,
                font,
                tr(game.lang, "msg.no_items" if mode == "item" else "msg.no_spells"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, picker_y),
            )
            return
        sel = getattr(game, "hotbar_list_selected", 0) % len(src)
        list_row_h = font.get_height() + 6
        max_rows = max(1, (panel.bottom - picker_y - 8) // list_row_h)
        page = sel // max_rows
        start = page * max_rows
        end = min(len(src), start + max_rows)
        for i in range(start, end):
            rect = pygame.Rect(
                panel.x + 16, picker_y - 2, panel.width - 32, font.get_height() + 4
            )
            _s(screen, rect, selected=i == sel)
            label = _u(game, src[i]) if mode == "item" else _v(game, src[i])
            _r(
                screen,
                font,
                _t(font, label, panel.width - 44),
                (255, 247, 170) if i == sel else (230, 230, 230),
                (0, 0, 0),
                (panel.x + 24, picker_y),
                thickness=2,
            )
            picker_y += list_row_h
    elif game.ui_mode == "equip_root":
        options = [
            tr(game.lang, "equip.change"),
            tr(game.lang, "equip.best"),
            tr(game.lang, "equip.put_down_all"),
        ]
        selected = getattr(game, "equip_root_selected", 0) % len(options)
        for i, line in enumerate(options):
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font.get_height() + 4
            )
            pygame.draw.rect(screen, (255, 255, 255), rect, 1, border_radius=4)
            if i == selected:
                pygame.draw.rect(screen, _l(), rect, 2, border_radius=4)
            _r(screen, font, line, (230, 230, 230), (255, 255, 255), (panel.x + 24, y))
            y += font.get_height() + 6
    elif game.ui_mode == "equip":
        tabs = [
            tr(game.lang, "equip.change"),
            tr(game.lang, "equip.best"),
            tr(game.lang, "equip.put_down_all"),
        ]
        tab_w = (panel.width - 40) // 3
        tab_y = y
        for i, t in enumerate(tabs):
            rx = panel.x + 16 + i * (tab_w + 4)
            rect = pygame.Rect(rx, tab_y - 2, tab_w, font.get_height() + 8)
            tab_selected = i == game.equip_root_selected
            tab_active = tab_selected and getattr(game, "equip_focus", "tabs") == "tabs"
            _s(screen, rect, selected=tab_active)
            if (
                tab_selected
                and (not tab_active)
                and (getattr(game, "equip_focus", "tabs") in ("slots", "items"))
            ):
                pygame.draw.rect(screen, (55, 55, 55), rect, border_radius=4)
                pygame.draw.rect(screen, (165, 165, 165), rect, 2, border_radius=4)
                tab_color = (230, 230, 230)
            else:
                tab_color = (255, 247, 170) if tab_selected else (230, 230, 230)
            _r(
                screen,
                font,
                _t(font, t, tab_w - 10),
                tab_color,
                (0, 0, 0),
                (rx + 6, tab_y),
                thickness=2,
            )
        y += font.get_height() + 14
        categories = game.get_equip_categories()
        non_rings = [c for c in categories if not c.startswith("ring")]
        rings = sorted(
            [c for c in categories if c.startswith("ring")],
            key=lambda s: int(s[4:]) if s[4:].isdigit() else 99,
        )
        categories = non_rings + rings
        pair_w = (panel.width - 40) // 2
        pair_gap = 8
        slot_w = max(60, int(pair_w * 0.35))
        val_w = pair_w - slot_w - pair_gap
        row_h = font.get_height() + 8
        cat_rows = (len(categories) + 1) // 2
        for r in range(cat_rows):
            for c in range(2):
                idx = r * 2 + c
                if idx >= len(categories):
                    continue
                name = categories[idx]
                base_x = panel.x + 16 + c * (pair_w + 8)
                ry = y + r * row_h
                slot_rect = pygame.Rect(base_x, ry - 2, slot_w, font.get_height() + 6)
                val_rect = pygame.Rect(
                    base_x + slot_w + pair_gap, ry - 2, val_w, font.get_height() + 6
                )
                is_sel = idx == game.equip_category_selected % len(categories)
                is_active = is_sel and getattr(game, "equip_focus", "tabs") == "slots"
                _s(screen, slot_rect, selected=is_active)
                _s(screen, val_rect, selected=is_active)
                if (
                    is_sel
                    and (not is_active)
                    and (getattr(game, "equip_focus", "tabs") == "items")
                ):
                    pygame.draw.rect(screen, (55, 55, 55), slot_rect, border_radius=4)
                    pygame.draw.rect(screen, (55, 55, 55), val_rect, border_radius=4)
                    pygame.draw.rect(
                        screen, (165, 165, 165), slot_rect, 2, border_radius=4
                    )
                    pygame.draw.rect(
                        screen, (165, 165, 165), val_rect, 2, border_radius=4
                    )
                label = _w(game, name)
                equipped = game.equipment.get(name) if name in game.equipment else None
                equip_label = (
                    _u(game, equipped) if equipped else tr(game.lang, "label.none")
                )
                slot_color = (
                    (230, 230, 230)
                    if is_sel
                    and (not is_active)
                    and (getattr(game, "equip_focus", "tabs") == "items")
                    else (255, 247, 170) if is_sel else (230, 230, 230)
                )
                _r(
                    screen,
                    font,
                    _t(font, label, slot_w - 10),
                    slot_color,
                    (0, 0, 0),
                    (slot_rect.x + 6, ry),
                    thickness=2,
                )
                _r(
                    screen,
                    font,
                    _t(font, equip_label, val_w - 10),
                    (230, 230, 230),
                    (0, 0, 0),
                    (val_rect.x + 6, ry),
                    thickness=2,
                )
        y += cat_rows * row_h + 10
        if categories:
            game.equip_category_selected = game.equip_category_selected % len(
                categories
            )
            game.equip_category = categories[game.equip_category_selected]
        equipables = game.get_equipable_items()
        slot_key = (
            "ring" if game.equip_category.startswith("ring") else game.equip_category
        )
        filtered = [
            n for n in equipables if game.item_defs.get(n, {}).get("slot") == slot_key
        ]
        if not filtered:
            surf = font.render(
                tr(game.lang, "msg.no_items_category"), True, (230, 230, 230)
            )
            screen.blit(surf, (panel.x + 20, y))
            return
        list_x = panel.x + 16
        list_y = y
        col_w2 = (panel.width - 40) // 2
        row_h2 = font.get_height() + 8
        selected = game.equip_selected % len(filtered)
        max_rows = max(1, (panel.bottom - list_y - 10) // row_h2)
        per_page = max_rows * 2
        page = selected // per_page
        start = page * per_page
        end = min(len(filtered), start + per_page)
        for i in range(start, end):
            name = filtered[i]
            li = i - start
            col = li % 2
            row = (i - start) // 2
            color = (255, 255, 0) if i == selected else (230, 230, 230)
            count = game.inventory.get(name, 0)
            label = f"{_u(game,name)} x{count}"
            rx = list_x + col * (col_w2 + 8)
            ry = list_y + row * row_h2
            rect = pygame.Rect(rx, ry - 2, col_w2, font.get_height() + 6)
            item_active = (
                i == selected and getattr(game, "equip_focus", "tabs") == "items"
            )
            _s(screen, rect, selected=item_active)
            item_color = color
            _r(
                screen,
                font,
                _t(font, label, col_w2 - 10),
                item_color,
                (0, 0, 0),
                (rx + 8, ry),
            )
    elif game.ui_mode == "equip_category":
        categories = game.get_equip_categories()
        col_w = (panel.width - 40) // 2
        y = panel.y + 48
        for i, name in enumerate(categories):
            is_sel = i == game.equip_category_selected
            color = (255, 255, 0) if is_sel else (230, 230, 230)
            label = _w(game, name)
            left_rect = pygame.Rect(panel.x + 16, y - 2, col_w, font.get_height() + 4)
            right_rect = pygame.Rect(
                panel.x + 24 + col_w, y - 2, col_w, font.get_height() + 4
            )
            pygame.draw.rect(screen, (255, 255, 255), left_rect, 1, border_radius=4)
            pygame.draw.rect(screen, (255, 255, 255), right_rect, 1, border_radius=4)
            if is_sel:
                pygame.draw.rect(screen, _l(), left_rect, 2, border_radius=4)
            equipped = game.equipment.get(name) if name in game.equipment else None
            equip_label = (
                _u(game, equipped) if equipped else tr(game.lang, "label.none")
            )
            _r(screen, font, label, color, (255, 255, 255), (left_rect.x + 8, y))
            _r(
                screen,
                font,
                equip_label,
                (230, 230, 230),
                (255, 255, 255),
                (right_rect.x + 8, y),
            )
            y += font.get_height() + 6
        items = game.get_equipable_items()
        bottom_y = panel.bottom - 88
        for i in range(3):
            if i >= len(items):
                break
            name = items[i]
            count = game.inventory.get(name, 0)
            line = f"{_u(game,name)} x{count}"
            _r(
                screen,
                font,
                line,
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 16, bottom_y + i * (font.get_height() + 6)),
            )
    elif game.ui_mode == "team":
        members = getattr(game, "team_members", [])
        _r(
            screen,
            font,
            tr(game.lang, "preview.team"),
            (230, 230, 230),
            (255, 255, 255),
            (panel.x + 20, y),
        )
        y += font.get_height() + 10
        if not members:
            _r(
                screen,
                font,
                tr(game.lang, "team.none"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, y),
            )
        else:
            selected = int(getattr(game, "team_selected", 0))
            for i, m in enumerate(members):
                line = m
                if m == "monst3r":
                    line = f"Monst3r  ({tr(game.lang,'team.detect')}: 4)"
                elif m == "wisadel":
                    line = f"Wisadel  ({tr(game.lang,'team.detect')}: 8, {tr(game.lang,'team.range')}: 5)"
                rect = pygame.Rect(
                    panel.x + 16, y - 2, panel.width - 32, font.get_height() + 6
                )
                _s(screen, rect, selected=i == selected)
                color = (255, 247, 170) if i == selected else (230, 230, 230)
                _r(
                    screen,
                    font,
                    _t(font, line, panel.width - 52),
                    color,
                    (0, 0, 0),
                    (panel.x + 24, y),
                    thickness=2,
                )
                y += font.get_height() + 8
            y += 8
            _r(
                screen,
                font,
                tr(game.lang, "team.hint_open_equip"),
                (200, 220, 240),
                (255, 255, 255),
                (panel.x + 20, y),
            )
    elif game.ui_mode == "team_equip_root":
        options = [
            tr(game.lang, "equip.change"),
            tr(game.lang, "equip.best"),
            tr(game.lang, "equip.put_down_all"),
        ]
        selected = getattr(game, "team_equip_root_selected", 0) % len(options)
        for i, line in enumerate(options):
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font.get_height() + 4
            )
            pygame.draw.rect(screen, (255, 255, 255), rect, 1, border_radius=4)
            if i == selected:
                pygame.draw.rect(screen, _l(), rect, 2, border_radius=4)
            _r(screen, font, line, (230, 230, 230), (255, 255, 255), (panel.x + 24, y))
            y += font.get_height() + 6
    elif game.ui_mode == "team_equip":
        tabs = [
            tr(game.lang, "equip.change"),
            tr(game.lang, "equip.best"),
            tr(game.lang, "equip.put_down_all"),
        ]
        members = (
            game.get_team_member_ids() if hasattr(game, "get_team_member_ids") else []
        )
        if not members:
            _r(
                screen,
                font,
                tr(game.lang, "team.none"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, y),
            )
            return
        m_idx = int(getattr(game, "team_equip_member_selected", 0)) % len(members)
        member = members[m_idx]
        _r(
            screen,
            font,
            tr(game.lang, "team.equip_title", member=member),
            (230, 230, 230),
            (255, 255, 255),
            (panel.x + 20, y),
        )
        y += font.get_height() + 10
        tab_w = (panel.width - 40) // 3
        tab_y = y
        for i, t in enumerate(tabs):
            rx = panel.x + 16 + i * (tab_w + 4)
            rect = pygame.Rect(rx, tab_y - 2, tab_w, font.get_height() + 8)
            tab_selected = i == game.team_equip_root_selected
            tab_active = (
                tab_selected and getattr(game, "team_equip_focus", "tabs") == "tabs"
            )
            _s(screen, rect, selected=tab_active)
            if (
                tab_selected
                and (not tab_active)
                and (getattr(game, "team_equip_focus", "tabs") in ("slots", "items"))
            ):
                pygame.draw.rect(screen, (55, 55, 55), rect, border_radius=4)
                pygame.draw.rect(screen, (165, 165, 165), rect, 2, border_radius=4)
                tab_color = (230, 230, 230)
            else:
                tab_color = (255, 247, 170) if tab_selected else (230, 230, 230)
            _r(
                screen,
                font,
                _t(font, t, tab_w - 10),
                tab_color,
                (0, 0, 0),
                (rx + 6, tab_y),
                thickness=2,
            )
        y += font.get_height() + 14
        categories = game.get_team_equip_categories()
        pair_w = (panel.width - 40) // 2
        pair_gap = 8
        slot_w = max(60, int(pair_w * 0.35))
        val_w = pair_w - slot_w - pair_gap
        row_h = font.get_height() + 8
        cat_rows = (len(categories) + 1) // 2
        for r in range(cat_rows):
            for c in range(2):
                idx = r * 2 + c
                if idx >= len(categories):
                    continue
                name = categories[idx]
                base_x = panel.x + 16 + c * (pair_w + 8)
                ry = y + r * row_h
                slot_rect = pygame.Rect(base_x, ry - 2, slot_w, font.get_height() + 6)
                val_rect = pygame.Rect(
                    base_x + slot_w + pair_gap, ry - 2, val_w, font.get_height() + 6
                )
                is_sel = idx == game.team_equip_slot_selected % len(categories)
                is_active = (
                    is_sel and getattr(game, "team_equip_focus", "tabs") == "slots"
                )
                _s(screen, slot_rect, selected=is_active)
                _s(screen, val_rect, selected=is_active)
                if (
                    is_sel
                    and (not is_active)
                    and (getattr(game, "team_equip_focus", "tabs") == "items")
                ):
                    pygame.draw.rect(screen, (55, 55, 55), slot_rect, border_radius=4)
                    pygame.draw.rect(screen, (55, 55, 55), val_rect, border_radius=4)
                    pygame.draw.rect(
                        screen, (165, 165, 165), slot_rect, 2, border_radius=4
                    )
                    pygame.draw.rect(
                        screen, (165, 165, 165), val_rect, 2, border_radius=4
                    )
                label = tr(game.lang, f"team.slot.{name}")
                equipped = (
                    game.get_team_equipment_item(member, name)
                    if hasattr(game, "get_team_equipment_item")
                    else None
                )
                equip_label = (
                    _u(game, equipped) if equipped else tr(game.lang, "label.none")
                )
                slot_color = (
                    (230, 230, 230)
                    if is_sel
                    and (not is_active)
                    and (getattr(game, "team_equip_focus", "tabs") == "items")
                    else (255, 247, 170) if is_sel else (230, 230, 230)
                )
                _r(
                    screen,
                    font,
                    _t(font, label, slot_w - 10),
                    slot_color,
                    (0, 0, 0),
                    (slot_rect.x + 6, ry),
                    thickness=2,
                )
                _r(
                    screen,
                    font,
                    _t(font, equip_label, val_w - 10),
                    (230, 230, 230),
                    (0, 0, 0),
                    (val_rect.x + 6, ry),
                    thickness=2,
                )
        y += cat_rows * row_h + 10
        if categories:
            game.team_equip_slot_selected = game.team_equip_slot_selected % len(
                categories
            )
            game.team_equip_category = categories[game.team_equip_slot_selected]
        equipables = game.get_team_equipable_items()
        slot_key = (
            "ring"
            if game.team_equip_category.startswith("ring")
            else game.team_equip_category
        )
        filtered = [
            n for n in equipables if game.item_defs.get(n, {}).get("slot") == slot_key
        ]
        if not filtered:
            surf = font.render(
                tr(game.lang, "msg.no_items_category"), True, (230, 230, 230)
            )
            screen.blit(surf, (panel.x + 20, y))
            return
        list_x = panel.x + 16
        list_y = y
        col_w2 = (panel.width - 40) // 2
        row_h2 = font.get_height() + 8
        selected = game.team_equip_item_selected % len(filtered)
        max_rows = max(1, (panel.bottom - list_y - 10) // row_h2)
        per_page = max_rows * 2
        page = selected // per_page
        start = page * per_page
        end = min(len(filtered), start + per_page)
        for i in range(start, end):
            name = filtered[i]
            li = i - start
            col = li % 2
            row = (i - start) // 2
            color = (255, 255, 0) if i == selected else (230, 230, 230)
            count = game.inventory.get(name, 0)
            label = f"{_u(game,name)} x{count}"
            rx = list_x + col * (col_w2 + 8)
            ry = list_y + row * row_h2
            rect = pygame.Rect(rx, ry - 2, col_w2, font.get_height() + 6)
            item_active = (
                i == selected and getattr(game, "team_equip_focus", "tabs") == "items"
            )
            _s(screen, rect, selected=item_active)
            _r(
                screen,
                font,
                _t(font, label, col_w2 - 10),
                color,
                (0, 0, 0),
                (rx + 8, ry),
            )
    elif game.ui_mode == "team_equip_category":
        members = (
            game.get_team_member_ids() if hasattr(game, "get_team_member_ids") else []
        )
        if not members:
            _r(
                screen,
                font,
                tr(game.lang, "team.none"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, y),
            )
            return
        m_idx = int(getattr(game, "team_equip_member_selected", 0)) % len(members)
        member = members[m_idx]
        _r(
            screen,
            font,
            tr(game.lang, "team.equip_title", member=member),
            (230, 230, 230),
            (255, 255, 255),
            (panel.x + 20, y),
        )
        y += font.get_height() + 10
        categories = game.get_team_equip_categories()
        col_w = (panel.width - 40) // 2
        for i, name in enumerate(categories):
            is_sel = i == game.team_equip_slot_selected
            color = (255, 255, 0) if is_sel else (230, 230, 230)
            label = tr(game.lang, f"team.slot.{name}")
            left_rect = pygame.Rect(panel.x + 16, y - 2, col_w, font.get_height() + 4)
            right_rect = pygame.Rect(
                panel.x + 24 + col_w, y - 2, col_w, font.get_height() + 4
            )
            pygame.draw.rect(screen, (255, 255, 255), left_rect, 1, border_radius=4)
            pygame.draw.rect(screen, (255, 255, 255), right_rect, 1, border_radius=4)
            if is_sel:
                pygame.draw.rect(screen, _l(), left_rect, 2, border_radius=4)
            equipped = (
                game.get_team_equipment_item(member, name)
                if hasattr(game, "get_team_equipment_item")
                else None
            )
            equip_label = (
                _u(game, equipped) if equipped else tr(game.lang, "label.none")
            )
            _r(screen, font, label, color, (255, 255, 255), (left_rect.x + 8, y))
            _r(
                screen,
                font,
                equip_label,
                (230, 230, 230),
                (255, 255, 255),
                (right_rect.x + 8, y),
            )
            y += font.get_height() + 6
    elif game.ui_mode == "mission_board":
        giver = getattr(game, "mission_board_giver", None)
        missions = (
            game.get_mission_board_entries(giver)
            if giver and hasattr(game, "get_mission_board_entries")
            else []
        )
        title = tr(game.lang, "mission.board.title")
        _r(screen, font, title, (210, 230, 255), (255, 255, 255), (panel.x + 20, y))
        y += font.get_height() + 8
        if not missions:
            _r(
                screen,
                font,
                tr(game.lang, "mission.board.no_missions"),
                (220, 220, 220),
                (255, 255, 255),
                (panel.x + 20, y),
            )
        else:
            selected = max(
                0,
                min(len(missions) - 1, int(getattr(game, "mission_board_selected", 0))),
            )
            left_w = max(260, min(320, panel.width // 3))
            left_x = panel.x + 16
            right_x = panel.x + left_w + 28
            right_w = panel.width - left_w - 44
            _r(
                screen,
                font,
                tr(game.lang, "mission.board.list"),
                (210, 230, 255),
                (255, 255, 255),
                (left_x, y),
            )
            _r(
                screen,
                font,
                tr(game.lang, "mission.board.detail"),
                (210, 230, 255),
                (255, 255, 255),
                (right_x, y),
            )
            y += font.get_height() + 8
            list_y = y
            list_font_gap = font.get_height() + 8
            for i, row in enumerate(missions):
                rect = pygame.Rect(
                    left_x,
                    list_y - 2 + i * list_font_gap,
                    left_w - 12,
                    font.get_height() + 6,
                )
                _s(screen, rect, selected=i == selected)
                status = row.get("status", "available")
                status_label = (
                    tr(game.lang, f"mission.board.{status}")
                    if tr(game.lang, f"mission.board.{status}")
                    else status
                )
                line = f"{row.get('title','Mission')} [{status_label}]"
                color = (255, 247, 170) if i == selected else (230, 230, 230)
                _r(
                    screen,
                    font,
                    _t(font, line, left_w - 20),
                    color,
                    (0, 0, 0),
                    (left_x + 8, list_y + i * list_font_gap),
                    thickness=2,
                )
            detail = missions[selected]
            detail_y = list_y
            detail_bottom = panel.bottom - font.get_height() - 26
            detail_truncated = False
            sections = [
                (tr(game.lang, "mission.board.briefing"), detail.get("briefing", [])),
                (tr(game.lang, "preview.objectives"), detail.get("objectives", [])),
                (tr(game.lang, "mission.board.rewards"), detail.get("rewards", [])),
                (
                    tr(game.lang, "mission.board.completion"),
                    detail.get("return_lines", []),
                ),
            ]
            status = detail.get("status", "available")
            status_line = (
                tr(game.lang, f"mission.board.{status}")
                if tr(game.lang, f"mission.board.{status}")
                else status
            )
            _r(
                screen,
                font,
                _t(font, f"{detail.get('title','')} [{status_line}]", right_w),
                (255, 255, 160),
                (0, 0, 0),
                (right_x, detail_y),
                thickness=2,
            )
            detail_y += font.get_height() + 8
            for heading, lines in sections:
                _r(
                    screen,
                    font,
                    heading,
                    (210, 230, 255),
                    (255, 255, 255),
                    (right_x, detail_y),
                )
                detail_y += font.get_height() + 5
                if not lines:
                    _r(
                        screen,
                        font,
                        "-",
                        (200, 200, 200),
                        (255, 255, 255),
                        (right_x + 10, detail_y),
                    )
                    detail_y += font.get_height() + 4
                    continue
                for raw in lines[:6]:
                    text = str(raw)
                    wrapped = _ab(font, text, right_w - 16)
                    for wrap_line in wrapped[:3]:
                        if detail_y + font.get_height() + 6 > detail_bottom:
                            detail_truncated = True
                            break
                        _r(
                            screen,
                            font,
                            wrap_line,
                            (230, 230, 230),
                            (0, 0, 0),
                            (right_x + 10, detail_y),
                            thickness=2,
                        )
                        detail_y += font.get_height() + 3
                    if detail_truncated:
                        break
                if detail_truncated:
                    break
                detail_y += 4
            if detail_truncated:
                _r(
                    screen,
                    font,
                    "↓ More",
                    (180, 205, 225),
                    (255, 255, 255),
                    (right_x, panel.bottom - font.get_height() - 18),
                    thickness=2,
                )
            _r(
                screen,
                font,
                tr(game.lang, "mission.board.hint"),
                (180, 200, 220),
                (255, 255, 255),
                (right_x, min(panel.bottom - font.get_height() - 24, detail_y + 8)),
            )
    elif game.ui_mode == "objective":
        for line in game.get_objective_lines():
            _r(screen, font, line, (230, 230, 230), (255, 255, 255), (panel.x + 20, y))
            y += font.get_height() + 6
        y += 8
        missions = [
            m
            for m in (
                game.get_trackable_missions()
                if hasattr(game, "get_trackable_missions")
                else []
            )
            if isinstance(m, dict)
        ]
        missions_title = tr(game.lang, "mission.board.list") or "missions"
        _r(
            screen,
            font,
            missions_title,
            (210, 230, 255),
            (255, 255, 255),
            (panel.x + 20, y),
        )
        y += font.get_height() + 6
        if not missions:
            empty_text = tr(game.lang, "mission.board.no_missions") or "no missions"
            _r(
                screen,
                font,
                empty_text,
                (220, 220, 220),
                (255, 255, 255),
                (panel.x + 20, y),
            )
        else:
            selected = max(
                0,
                min(
                    len(missions) - 1, int(getattr(game, "objective_selected", 0) or 0)
                ),
            )
            max_bottom = panel.bottom - font.get_height() - 24
            truncated = False
            for i, row in enumerate(missions):
                if y + font.get_height() + 8 > max_bottom:
                    truncated = True
                    break
                status = str(row.get("status", "active"))
                status_label = tr(game.lang, f"mission.board.{status}") or status
                label = (
                    str(row.get("name") or row.get("giver") or "Mission").strip()
                    or "Mission"
                )
                text = str(row.get("text") or "").strip()
                line = f"{label}: {text}" if text else label
                if status_label and status_label not in line:
                    line = f"{line} [{status_label}]"
                rect = pygame.Rect(
                    panel.x + 16, y - 2, panel.width - 32, font.get_height() + 6
                )
                _s(screen, rect, selected=i == selected)
                _r(
                    screen,
                    font,
                    _t(font, line, panel.width - 44),
                    (230, 230, 230),
                    (0, 0, 0),
                    (panel.x + 24, y),
                    thickness=2,
                )
                y += font.get_height() + 8
            if truncated:
                _r(
                    screen,
                    font,
                    "↓ More",
                    (180, 205, 225),
                    (255, 255, 255),
                    (panel.x + 24, panel.bottom - font.get_height() - 18),
                    thickness=2,
                )
            selected_row = missions[selected]
            detail_name = (
                str(
                    selected_row.get("name") or selected_row.get("giver") or "Mission"
                ).strip()
                or "Mission"
            )
            detail_text = str(selected_row.get("text") or "").strip()
            detail_lines = [
                str(line or "").strip()
                for line in (selected_row.get("detail_lines") or [])
                if str(line or "").strip()
            ]
            detail_status = str(selected_row.get("status", "active"))
            status_line = (
                tr(game.lang, f"mission.board.{detail_status}") or detail_status
            )
            if y + font.get_height() * 2 + 18 < panel.bottom - 12:
                y += 8
                _r(
                    screen,
                    font,
                    detail_name,
                    (255, 247, 170),
                    (255, 255, 255),
                    (panel.x + 20, y),
                    thickness=2,
                )
                y += font.get_height() + 4
                if status_line:
                    _r(
                        screen,
                        font,
                        status_line,
                        (200, 220, 240),
                        (255, 255, 255),
                        (panel.x + 20, y),
                        thickness=2,
                    )
                    y += font.get_height() + 4
                detail_chunks = []
                if detail_lines:
                    for line in detail_lines:
                        detail_chunks.extend(_ab(font, line, panel.width - 40))
                elif detail_text:
                    detail_chunks = _ab(font, detail_text, panel.width - 40)
                if detail_chunks:
                    for chunk in detail_chunks:
                        if y + font.get_height() + 8 > panel.bottom - 18:
                            _r(
                                screen,
                                font,
                                "↓ More",
                                (180, 205, 225),
                                (255, 255, 255),
                                (panel.x + 20, panel.bottom - font.get_height() - 18),
                                thickness=2,
                            )
                            break
                        _r(
                            screen,
                            font,
                            chunk,
                            (230, 230, 230),
                            (255, 255, 255),
                            (panel.x + 20, y),
                            thickness=2,
                        )
                        y += font.get_height() + 4
    elif game.ui_mode == "skill_tree":
        nodes = game.get_skill_tree_nodes()
        if not nodes:
            _r(
                screen,
                font,
                tr(game.lang, "msg.no_skills"),
                (230, 230, 230),
                (255, 255, 255),
                (panel.x + 20, y),
            )
            return
        _r(
            screen,
            font,
            f"{tr(game.lang,'label.sp')}: {game.player_skill_points}",
            (230, 230, 230),
            (255, 255, 255),
            (panel.x + 20, y),
        )
        y += font.get_height() + 10
        selected = game.skill_tree_selected % len(nodes)
        for i, n in enumerate(nodes):
            state = (
                tr(game.lang, "skill.unlocked")
                if n["unlocked"]
                else tr(game.lang, "skill.locked")
            )
            line = (
                f"{n['name']}  [{state}]  ({tr(game.lang,'label.cost')}: {n['cost']})"
            )
            color = (255, 255, 0) if i == selected else (230, 230, 230)
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font.get_height() + 4
            )
            _s(screen, rect, selected=i == selected)
            _r(screen, font, line, color, (255, 255, 255), (panel.x + 24, y))
            y += font.get_height() + 8
    elif game.ui_mode == "save":
        feedback = getattr(game, "save_feedback", None)
        saved_slot = feedback[0] if feedback and time.monotonic() < feedback[1] else None
        for i in range(3):
            selected = i == game.save_selected
            color = (255, 255, 0) if selected else (230, 230, 230)
            line = tr(game.lang, "continue.slot", slot=i + 1)
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font.get_height() + 4
            )
            _s(screen, rect, selected=selected)
            if i + 1 == saved_slot:
                pygame.draw.rect(screen, (113, 213, 160), rect, 2, border_radius=5)
                line += f"  ·  {tr(game.lang, 'continue.exists')}"
            _r(screen, font, line, color, (255, 255, 255), (panel.x + 24, y))
            y += font.get_height() + 10
        hint = font.render(tr(game.lang, "hint.save"), True, (200, 200, 200))
        screen.blit(hint, (panel.x + 20, panel.bottom - 30))
    elif game.ui_mode == "leave_confirm":
        prompt, options = get_leave_prompt(game)
        surf = font.render(prompt, True, (230, 230, 230))
        screen.blit(surf, (panel.x + 20, y))
        y += font.get_height() + 10
        for i, opt in enumerate(options):
            color = (255, 255, 0) if i == game.leave_selected else (230, 230, 230)
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font.get_height() + 4
            )
            _s(screen, rect, selected=i == game.leave_selected)
            _r(screen, font, opt, color, (255, 255, 255), (panel.x + 24, y))
            y += font.get_height() + 6
    elif game.ui_mode == "level_skipper":
        available = game.inventory.get("rogue level skipper", 0)
        title = tr(game.lang, "msg.skipper_prompt")
        _r(screen, font, title, (230, 230, 230), (255, 255, 255), (panel.x + 20, y))
        y += font.get_height() + 14
        line = tr(
            game.lang,
            "msg.skipper_amount",
            count=game.level_skip_amount,
            max_count=available,
        )
        rect = pygame.Rect(panel.x + 16, y - 2, panel.width - 32, font.get_height() + 8)
        pygame.draw.rect(screen, (255, 255, 255), rect, 1, border_radius=4)
        pygame.draw.rect(screen, _l(), rect, 2, border_radius=4)
        _r(screen, font, line, (255, 255, 0), (255, 255, 255), (panel.x + 24, y))
        y += font.get_height() + 18
        hint = tr(game.lang, "msg.skipper_hint")
        _r(screen, font, hint, (200, 200, 200), (255, 255, 255), (panel.x + 20, y))


def get_leave_prompt(game):
    return ("leave", ["starter menu", "leave game", "go back"])


def draw_player_ui(game, screen):
    font = _q(18)
    player = getattr(game, "player", None)
    if player is not None:
        hp = getattr(player, "hp", 0)
        max_hp = getattr(player, "max_hp", hp)
        mp = getattr(player, "mp", 0)
        max_mp = getattr(player, "max_mp", mp)
        hp_text = f"{tr(game.lang,'label.hp')}: {hp}/{max_hp}"
        mp_text = f"{tr(game.lang,'label.mp')}: {mp}/{max_mp}"
        bar_h = 56
        bar_rect = pygame.Rect(
            0, screen.get_height() - bar_h, screen.get_width(), bar_h
        )
        pygame.draw.rect(screen, (20, 24, 28), bar_rect)
        pygame.draw.rect(screen, (180, 200, 220), bar_rect, 2)
        surf_hp = font.render(hp_text, True, (255, 200, 200))
        surf_mp = font.render(mp_text, True, (200, 220, 255))
        shadow_hp = font.render(hp_text, True, (0, 0, 0))
        shadow_mp = font.render(mp_text, True, (0, 0, 0))
        y0 = screen.get_height() - bar_h + 6
        _r(screen, font, hp_text, (255, 200, 200), (255, 255, 255), (16, y0))
        _r(
            screen,
            font,
            mp_text,
            (200, 220, 255),
            (255, 255, 255),
            (16, y0 + surf_hp.get_height() + 4),
        )
        hb_font = _q(13, bold=True)
        slots = (
            game.item_hotbar_slots
            if getattr(game, "active_hotbar", "item") == "item"
            else game.magic_hotbar_slots
        )
        hb_w = screen.get_width() - 24
        hb_h = 34
        hb_x = 12
        hb_y = bar_rect.y - hb_h - 8
        pygame.draw.rect(screen, (8, 12, 18), (hb_x, hb_y, hb_w, hb_h))
        pygame.draw.rect(screen, (120, 150, 180), (hb_x, hb_y, hb_w, hb_h), 1)
        slot_w = (hb_w - 18) // 10
        for i in range(10):
            sx = hb_x + 6 + i * (slot_w + 1)
            sy = hb_y + 4
            rect = pygame.Rect(sx, sy, slot_w, hb_h - 8)
            pygame.draw.rect(screen, (0, 0, 0), rect)
            pygame.draw.rect(screen, (90, 110, 130), rect, 1)
            key = str(i + 1) if i < 9 else "0"
            _r(
                screen,
                hb_font,
                key,
                (170, 190, 220),
                (0, 0, 0),
                (sx + 2, sy + 1),
                thickness=1,
            )
            name = slots[i]
            if name:
                label = (
                    _u(game, name) if game.active_hotbar == "item" else _v(game, name)
                )
                _r(
                    screen,
                    hb_font,
                    _t(hb_font, label, slot_w - 6),
                    (230, 230, 230),
                    (0, 0, 0),
                    (sx + 2, sy + 14),
                    thickness=1,
                )


def draw_messages(game, screen):
    if not game.message_queue:
        return
    font = _q(14)
    messages = list(game.message_queue)[-3:]
    y = screen.get_height() - (56 + 34 + 12)
    if game.ui_mode == "dialog" and game.dialog_data and game.dialog_node:
        panel_h = screen.get_height() // 4
        panel_top = screen.get_height() - 48 - panel_h
        y = min(y, panel_top - 10)
    now = time.time()
    for msg in reversed(messages):
        created = msg.get("created", now)
        age = now - created
        alpha = 255
        if age > game.message_show_time:
            fade_age = min(age - game.message_show_time, game.message_fade_time)
            alpha = int(255 * (1 - fade_age / game.message_fade_time))
        lines = msg.get("lines")
        if not lines:
            lines = [msg.get("text", "")]
        max_w = 0
        total_h = len(lines) * (font.get_height() + 4)
        for line in lines:
            max_w = max(max_w, font.size(line)[0])
        box_w = max_w + 16
        box_h = total_h + 10
        box_x = screen.get_width() - box_w - 12
        box_y = y - box_h + 6
        bg = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        bg.fill((10, 12, 16, min(200, alpha)))
        screen.blit(bg, (box_x, box_y))
        for line in reversed(lines):
            surf = font.render(line, True, (255, 255, 255))
            surf.set_alpha(alpha)
            x = screen.get_width() - surf.get_width() - 16
            y -= font.get_height() + 4
            screen.blit(surf, (x, y))
        y -= 6


def draw_tutorial_panel(game, screen):
    core = getattr(game, "tutorial_core", None)
    if not core or not getattr(core, "active", False):
        return
    payload = core.get_ui_payload() if hasattr(core, "get_ui_payload") else None
    if not payload:
        return
    font_title = _q(16, bold=True)
    font_body = _q(14)
    panel_w = int(screen.get_width() * 0.58)
    panel_h = int(screen.get_height() * 0.15)
    panel_x = int((screen.get_width() - panel_w) * 0.38)
    bar_h = 56
    hotbar_h = 34
    panel_y = screen.get_height() - (bar_h + hotbar_h + panel_h + 20)
    panel = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
    shade = pygame.Surface((panel.width, panel.height), pygame.SRCALPHA)
    shade.fill((8, 16, 30, 210))
    screen.blit(shade, (panel.x, panel.y))
    pygame.draw.rect(screen, (180, 220, 255), panel, 2, border_radius=8)
    speaker = str(payload.get("speaker", "dev"))
    title = str(payload.get("title", "Tutorial"))
    hint = str(payload.get("hint", ""))
    progress = str(payload.get("progress", ""))
    countdown = payload.get("countdown", None)
    _r(
        screen,
        font_title,
        f"{speaker}:",
        (170, 220, 255),
        (0, 0, 0),
        (panel.x + 12, panel.y + 10),
        thickness=2,
    )
    _r(
        screen,
        font_title,
        title,
        (245, 245, 245),
        (0, 0, 0),
        (panel.x + 84, panel.y + 10),
        thickness=2,
    )
    if progress:
        _r(
            screen,
            font_body,
            progress,
            (255, 240, 170),
            (0, 0, 0),
            (panel.right - 150, panel.y + 12),
            thickness=2,
        )
    lines = _ab(font_body, hint, panel.width - 24)
    yy = panel.y + 36
    for line in lines[:3]:
        _r(
            screen,
            font_body,
            line,
            (225, 235, 245),
            (0, 0, 0),
            (panel.x + 12, yy),
            thickness=1,
        )
        yy += font_body.get_height() + 4
    if countdown is not None:
        ctext = tr(game.lang, "tutorial.dev.countdown", sec=int(countdown))
        _r(
            screen,
            font_body,
            ctext,
            (255, 210, 150),
            (0, 0, 0),
            (panel.x + 12, panel.bottom - 24),
            thickness=2,
        )


def _aa(screen, panel, game, font):
    nodes = dict(getattr(game, "world_map_nodes", {}) or {})
    structured = bool(nodes) and all(
        isinstance(meta, dict) and isinstance(meta.get("position"), list)
        for meta in nodes.values()
    )
    if not structured:
        _draw_world_map_legacy(screen, panel, game, font)
        return

    lang = "zh" if str(getattr(game, "lang", "en")).lower().startswith("zh") else "en"
    title_font = _q(18, bold=True)
    node_font = _q(13, bold=True)
    status_font = _q(11)
    group_font = _q(13, bold=True)
    title = tr(game.lang, "map.title")
    _r(
        screen,
        title_font,
        title,
        (235, 245, 255),
        (0, 0, 0),
        (panel.x + 16, panel.y + 10),
        thickness=2,
    )
    source = str(getattr(game, "world_map_source", "") or "")
    using_fallback = source == "portal_fallback"
    source_text = tr(
        game.lang,
        "map.source.fallback" if using_fallback else "map.source.structured",
        count=len(nodes),
    )
    source_font = _q(11, bold=True)
    source_surf = source_font.render(
        source_text,
        True,
        (240, 155, 135) if using_fallback else (135, 205, 165),
    )
    screen.blit(source_surf, (panel.right - source_surf.get_width() - 16, panel.y + 15))

    map_rect = pygame.Rect(
        panel.x + 12,
        panel.y + 40,
        panel.width - 24,
        panel.height - 76,
    )
    pygame.draw.rect(screen, (5, 17, 29), map_rect)
    pygame.draw.rect(screen, (125, 165, 190), map_rect, 1)

    canvas = getattr(game, "world_map_canvas", {}) or {}
    canvas_w = max(map_rect.width, int(canvas.get("width", map_rect.width) or map_rect.width))
    canvas_h = max(map_rect.height, int(canvas.get("height", map_rect.height) or map_rect.height))
    current_map = str(getattr(getattr(game, "map", None), "name", "") or "")
    current_id = current_map if current_map in nodes else "rogue" if current_map == "rogue" else current_map

    if not bool(getattr(game, "world_map_pan_initialized", False)):
        if hasattr(game, "reset_world_map_reticle"):
            game.reset_world_map_reticle()
        else:
            current_meta = nodes.get(current_id, {})
            position = current_meta.get("position", [canvas_w / 2, canvas_h / 2])
            game.world_map_reticle_x = float(position[0])
            game.world_map_reticle_y = float(position[1])
            game.world_map_pan_initialized = True

    max_pan_x = max(0.0, float(canvas_w - map_rect.width))
    max_pan_y = max(0.0, float(canvas_h - map_rect.height))
    reticle_world_x = float(getattr(game, "world_map_reticle_x", canvas_w / 2))
    reticle_world_y = float(getattr(game, "world_map_reticle_y", canvas_h / 2))
    pan_x = max(0.0, min(max_pan_x, reticle_world_x - map_rect.width / 2))
    pan_y = max(0.0, min(max_pan_y, reticle_world_y - map_rect.height / 2))
    game.world_map_pan_x = pan_x
    game.world_map_pan_y = pan_y

    def to_screen(position):
        return (
            int(map_rect.x + float(position[0]) - pan_x),
            int(map_rect.y + float(position[1]) - pan_y),
        )

    def node_label(meta):
        key = "label_zh" if lang == "zh" else "label_en"
        return str(meta.get(key) or meta.get("label_en") or meta.get("id") or "")

    explored = set(getattr(game, "explored_maps", set()) or set())
    if current_id:
        explored.add(current_id)
    old_clip = screen.get_clip()
    screen.set_clip(map_rect)

    # A quiet grid makes panning readable without competing with route lines.
    grid_step = 80
    start_x = int(pan_x // grid_step) * grid_step
    start_y = int(pan_y // grid_step) * grid_step
    for wx in range(start_x, int(pan_x + map_rect.width) + grid_step, grid_step):
        sx = int(map_rect.x + wx - pan_x)
        pygame.draw.line(screen, (12, 31, 45), (sx, map_rect.y), (sx, map_rect.bottom), 1)
    for wy in range(start_y, int(pan_y + map_rect.height) + grid_step, grid_step):
        sy = int(map_rect.y + wy - pan_y)
        pygame.draw.line(screen, (12, 31, 45), (map_rect.x, sy), (map_rect.right, sy), 1)

    groups = [
        group
        for group in (getattr(game, "world_map_groups", []) or [])
        if isinstance(group, dict)
    ]
    groups_by_id = {str(group.get("id")): group for group in groups}

    def group_depth(group):
        depth = 0
        parent_id = str(group.get("parent", "") or "")
        visited = set()
        while parent_id and parent_id in groups_by_id and parent_id not in visited:
            visited.add(parent_id)
            depth += 1
            parent_id = str(groups_by_id[parent_id].get("parent", "") or "")
        return depth

    # Parent regions must be painted before their nested geographic sections.
    for group in sorted(groups, key=group_depth):
        rect_data = group.get("rect") if isinstance(group, dict) else None
        if not isinstance(rect_data, list) or len(rect_data) < 4:
            continue
        gx, gy = to_screen(rect_data[:2])
        group_rect = pygame.Rect(gx, gy, int(rect_data[2]), int(rect_data[3]))
        if not group_rect.colliderect(map_rect):
            continue
        nested = bool(group.get("parent"))
        is_region = str(group.get("level", "") or "") == "region"
        group_surface = pygame.Surface(group_rect.size, pygame.SRCALPHA)
        group_surface.fill((18, 43, 59, 24) if is_region else (24, 52, 70, 42))
        screen.blit(group_surface, group_rect.topleft)
        border_color = (82, 126, 148) if nested else (62, 94, 112)
        pygame.draw.rect(
            screen,
            border_color,
            group_rect,
            2 if is_region else 1,
            border_radius=8,
        )
        key = "label_zh" if lang == "zh" else "label_en"
        label = str(group.get(key) or group.get("label_en") or group.get("id") or "")
        label_surface = group_font.render(label, True, (135, 175, 195) if nested else (115, 150, 170))
        depth = group_depth(group)
        visible_group = group_rect.clip(map_rect)
        label_x = max(group_rect.x + 6, visible_group.x + 6)
        label_y = max(group_rect.y + 4, map_rect.y + 4 + depth * 24)
        label_y = min(label_y, visible_group.bottom - label_surface.get_height() - 4)
        label_rect = pygame.Rect(
            label_x,
            label_y,
            label_surface.get_width() + 8,
            label_surface.get_height() + 4,
        )
        pygame.draw.rect(screen, (5, 17, 29), label_rect, border_radius=3)
        _r(
            screen,
            group_font,
            label,
            (135, 175, 195) if nested else (115, 150, 170),
            (0, 0, 0),
            (label_rect.x + 4, label_rect.y + 2),
            thickness=1,
        )

    centers = {
        node_id: to_screen(meta.get("position", [0, 0]))
        for node_id, meta in nodes.items()
    }
    for edge in getattr(game, "world_map_edges", []) or []:
        if isinstance(edge, dict):
            source = edge.get("from")
            target = edge.get("to")
            edge_type = str(edge.get("type", "route") or "route")
        elif isinstance(edge, (list, tuple)) and len(edge) >= 2:
            source, target = edge[0], edge[1]
            edge_type = "route"
        else:
            continue
        if source not in centers or target not in centers:
            continue
        source_meta = nodes.get(source, {})
        target_meta = nodes.get(target, {})
        source_known = source in explored or source_meta.get("map") in explored
        target_known = target in explored or target_meta.get("map") in explored
        if source_known and target_known:
            edge_color = (115, 170, 196) if edge_type != "story" else (205, 176, 100)
        else:
            edge_color = (55, 66, 75)
        pygame.draw.line(screen, edge_color, centers[source], centers[target], 3)

    type_sizes = {
        "hub": (130, 48),
        "interior": (112, 40),
        "story": (112, 46),
        "checkpoint": (112, 44),
        "junction": (124, 46),
    }
    for node_id, meta in nodes.items():
        center = centers[node_id]
        size = type_sizes.get(str(meta.get("type", "area")), (124, 44))
        rect = pygame.Rect(0, 0, size[0], size[1])
        rect.center = center
        if not rect.colliderect(map_rect.inflate(30, 30)):
            continue
        node_map = str(meta.get("map") or node_id)
        known = node_id in explored or node_map in explored
        is_current = node_id == current_id or node_map == current_map
        if is_current:
            fill, border = (28, 91, 132), (225, 246, 255)
        elif known:
            fill, border = (24, 58, 79), (135, 187, 214)
        else:
            fill, border = (43, 48, 53), (82, 88, 94)
        pygame.draw.rect(screen, fill, rect, border_radius=5)
        pygame.draw.rect(screen, border, rect, 2, border_radius=5)
        label = _t(node_font, node_label(meta), rect.width - 10)
        label_color = (245, 250, 255) if known or is_current else (180, 184, 188)
        label_surf = node_font.render(label, True, label_color)
        screen.blit(label_surf, (rect.centerx - label_surf.get_width() // 2, rect.y + 5))
        if is_current:
            status = tr(game.lang, "map.current")
        elif known:
            status = tr(game.lang, "map.explored")
        else:
            status = tr(game.lang, "map.locked")
        status_surf = status_font.render(status, True, border)
        screen.blit(status_surf, (rect.centerx - status_surf.get_width() // 2, rect.bottom - 15))

    campfire_markers = (
        game.get_visible_campfire_markers()
        if hasattr(game, "get_visible_campfire_markers")
        else []
    )
    game.world_map_campfire_hitboxes = {}
    marker_image = _b("campfire_nobg.png", (30, 30))
    for marker in campfire_markers:
        marker_id = str(marker.get("id", "") or "")
        marker_center = to_screen(marker.get("world_position", [0, 0]))
        marker_rect = pygame.Rect(0, 0, 32, 32)
        marker_rect.center = marker_center
        if not marker_rect.colliderect(map_rect):
            continue
        lit = marker.get("state") == "activated_lit"
        if lit:
            pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 260.0)
            pygame.draw.circle(
                screen,
                (225, 139, 53),
                marker_center,
                int(18 + pulse * 3),
                2,
            )
        if marker_image is not None:
            image = marker_image.copy()
            if not lit:
                image.fill((58, 64, 70, 170), special_flags=pygame.BLEND_RGBA_MULT)
            screen.blit(image, marker_rect.topleft)
        else:
            pygame.draw.circle(
                screen,
                (240, 145, 55) if lit else (68, 75, 80),
                marker_center,
                10,
            )
        game.world_map_campfire_hitboxes[marker_id] = marker_rect.copy()

    state = str(getattr(game, "world_map_reticle_state", "FREE") or "FREE")
    reticle_center = to_screen([reticle_world_x, reticle_world_y])
    reticle_size = 30 if state == "SNAPPED" else 38 if state == "ATTRACTING" else 46
    reticle_rect = pygame.Rect(0, 0, reticle_size, reticle_size)
    reticle_rect.center = reticle_center
    reticle_rect.clamp_ip(map_rect)
    guide_color = (236, 205, 112) if state == "SNAPPED" else (130, 190, 215)
    guide_lines = [
        ((map_rect.left, reticle_rect.centery), (reticle_rect.left, reticle_rect.centery)),
        ((reticle_rect.right, reticle_rect.centery), (map_rect.right, reticle_rect.centery)),
        ((reticle_rect.centerx, map_rect.top), (reticle_rect.centerx, reticle_rect.top)),
        ((reticle_rect.centerx, reticle_rect.bottom), (reticle_rect.centerx, map_rect.bottom)),
    ]
    game.world_map_reticle_screen_rect = reticle_rect.copy()
    game.world_map_guide_lines = list(guide_lines)
    for start, end in guide_lines:
        pygame.draw.line(screen, guide_color, start, end, 1)
    pygame.draw.rect(
        screen,
        guide_color,
        reticle_rect,
        3 if state == "SNAPPED" else 2,
        border_radius=4,
    )
    corner = max(5, reticle_size // 4)
    for x1, y1, x2, y2 in (
        (reticle_rect.left, reticle_rect.top, reticle_rect.left + corner, reticle_rect.top),
        (reticle_rect.left, reticle_rect.top, reticle_rect.left, reticle_rect.top + corner),
        (reticle_rect.right, reticle_rect.top, reticle_rect.right - corner, reticle_rect.top),
        (reticle_rect.right, reticle_rect.top, reticle_rect.right, reticle_rect.top + corner),
        (reticle_rect.left, reticle_rect.bottom, reticle_rect.left + corner, reticle_rect.bottom),
        (reticle_rect.left, reticle_rect.bottom, reticle_rect.left, reticle_rect.bottom - corner),
        (reticle_rect.right, reticle_rect.bottom, reticle_rect.right - corner, reticle_rect.bottom),
        (reticle_rect.right, reticle_rect.bottom, reticle_rect.right, reticle_rect.bottom - corner),
    ):
        pygame.draw.line(screen, (245, 235, 175), (x1, y1), (x2, y2), 2)

    if state == "SNAPPED":
        marker_id = str(getattr(game, "world_map_reticle_target", "") or "")
        marker = next((row for row in campfire_markers if row.get("id") == marker_id), None)
        if marker:
            key = "label_zh" if lang == "zh" else "label_en"
            destination = str(marker.get(key) or marker.get("label_en") or marker.get("map"))
            prompt_w, prompt_h = 230, 68
            prompt_x = max(
                map_rect.left + 6,
                min(map_rect.right - prompt_w - 6, reticle_rect.centerx - prompt_w // 2),
            )
            prompt_y = reticle_rect.bottom + 10
            if prompt_y + prompt_h > map_rect.bottom - 6:
                prompt_y = reticle_rect.top - prompt_h - 10
            prompt_rect = pygame.Rect(prompt_x, prompt_y, prompt_w, prompt_h)
            pygame.draw.rect(screen, (7, 18, 27), prompt_rect, border_radius=6)
            pygame.draw.rect(screen, (222, 191, 104), prompt_rect, 2, border_radius=6)
            name_surf = node_font.render(destination, True, (245, 238, 205))
            screen.blit(name_surf, (prompt_rect.centerx - name_surf.get_width() // 2, prompt_rect.y + 8))
            action = status_font.render(
                tr(game.lang, "campfire.map_prompt"), True, (205, 225, 235)
            )
            screen.blit(action, (prompt_rect.centerx - action.get_width() // 2, prompt_rect.y + 38))

    screen.set_clip(old_clip)
    hint = tr(game.lang, "map.controls")
    hint_surf = status_font.render(hint, True, (170, 195, 210))
    screen.blit(
        hint_surf,
        (panel.centerx - hint_surf.get_width() // 2, panel.bottom - 25),
    )


def _draw_world_map_legacy(screen, panel, game, font):
    nodes_all = dict(getattr(game, "world_map_nodes", {}) or {})
    edges_all = list(getattr(game, "world_map_edges", []) or [])
    nodes = dict(nodes_all)
    edges = [e for e in edges_all if e[0] in nodes and e[1] in nodes]
    if not nodes:
        return
    explored = set(getattr(game, "explored_maps", set()) or set())
    cur = (
        game.map.name
        if game.map.name in nodes
        else "rogue" if game.map.name == "rogue" else game.map.name
    )
    if cur not in nodes and game.map.name == "rogue":
        nodes["rogue"] = {
            "w": max(1, int(getattr(game.map, "w", 20))),
            "h": max(1, int(getattr(game.map, "h", 20))),
        }
        cur = "rogue"
    if cur:
        explored.add(cur)
    old_clip = screen.get_clip()
    screen.set_clip(panel)
    map_rect = pygame.Rect(
        panel.x + 18, panel.y + 48, panel.width - 36, panel.height - 72
    )
    centers = {}
    rects = {}
    anchor_base = {
        "tutorial.json": (0.08, 0.22),
        "map_1.json": (0.18, 0.52),
        "map_2.json": (0.50, 0.52),
        "map_3.json": (0.82, 0.52),
        "old_checkpoint_ruins.json": (0.10, 0.72),
        "broken_residential_block.json": (0.22, 0.78),
        "infected_market_street.json": (0.34, 0.72),
        "rusted_industrial_yard.json": (0.50, 0.82),
        "burnt_supply_route.json": (0.50, 0.68),
        "contaminated_drainage_zone.json": (0.66, 0.72),
        "collapsed_service_tunnel.json": (0.78, 0.78),
        "sealed_research_outpost.json": (0.62, 0.24),
        "silent_catastrophe_crater.json": (0.90, 0.74),
        "abandoned_relay_station.json": (0.92, 0.36),
        "ritc.json": (0.50, 0.14),
        "ritc_training_area.json": (0.34, 0.10),
        "ritc_shopping_area.json": (0.44, 0.06),
        "ritc_mission_house.json": (0.56, 0.06),
        "ritc_dormitory.json": (0.66, 0.10),
        "ritc_medical_area.json": (0.76, 0.14),
        "rogue": (0.86, 0.12),
        "rouge_options.json": (0.92, 0.18),
        "farm_01.json": (0.50, 0.93),
    }
    label_map = {
        "tutorial": "tutorial",
        "map_1": "map1",
        "map_2": "map2",
        "map_3": "map3",
        "ritc": "RITC",
        "ritc_training_area": "training",
        "ritc_shopping_area": "shopping",
        "ritc_mission_house": "mission house",
        "ritc_dormitory": "dormitory",
        "ritc_medical_area": "medical",
        "abandoned_relay_station": "relay",
        "broken_residential_block": "residential",
        "burnt_supply_route": "supply route",
        "collapsed_service_tunnel": "service tunnel",
        "contaminated_drainage_zone": "drainage",
        "infected_market_street": "market street",
        "old_checkpoint_ruins": "checkpoint",
        "rusted_industrial_yard": "industrial yard",
        "sealed_research_outpost": "research outpost",
        "silent_catastrophe_crater": "crater",
        "rouge_options": "rogue rest",
        "farm_01": "farm",
    }
    focus = cur if cur in anchor_base else "map_2.json"
    focus_src = anchor_base.get(focus, (0.5, 0.55))
    focus_dst = (0.5, 0.55)
    dx = focus_dst[0] - focus_src[0]
    dy = focus_dst[1] - focus_src[1]
    anchor = {}
    for k, (rx, ry) in anchor_base.items():
        anchor[k] = (rx + dx, ry + dy)
    fallback_count = 0
    for name, meta in nodes.items():
        mw = max(1.0, float(meta.get("w", 20)))
        mh = max(1.0, float(meta.get("h", 20)))
        box_w = max(52, min(190, int(mw * 2.4)))
        box_h = max(36, min(130, int(mh * 2.4)))
        if name in anchor:
            rx, ry = anchor[name]
        else:
            rx = 0.16 + fallback_count % 5 * 0.17
            ry = 0.87 + fallback_count // 5 * 0.09
            fallback_count += 1
        cx = int(map_rect.x + map_rect.width * rx)
        cy = int(map_rect.y + map_rect.height * ry)
        r = pygame.Rect(0, 0, box_w, box_h)
        r.center = (cx, cy)
        rects[name] = r
        centers[name] = (cx, cy)
    for a, b in edges:
        if a in centers and b in centers:
            pygame.draw.line(screen, (105, 125, 145), centers[a], centers[b], 2)
    for name, r in rects.items():
        known = name in explored
        fill = (68, 78, 88) if not known else (30, 62, 86)
        border = (0, 0, 0) if not known else (170, 210, 235)
        pygame.draw.rect(screen, fill, r)
        pygame.draw.rect(screen, border, r, 2)
        if known:
            raw = name.replace(".json", "")
            if raw == "rogue":
                label = f"rogue L{int(getattr(game,'rogue_layer',0))}"
            else:
                label = label_map.get(raw, raw.replace("_", " "))
            _r(screen, font, label, (235, 245, 255), (0, 0, 0), (r.x - 2, r.y - 18))
        else:
            _r(screen, font, "未命名", (180, 180, 180), (0, 0, 0), (r.x + 2, r.y - 18))
    if cur in rects:
        r = rects[cur]
        dot = pygame.Rect(0, 0, 8, 8)
        dot.center = r.center
        pygame.draw.rect(screen, (45, 155, 255), dot)
        pygame.draw.rect(screen, (220, 245, 255), dot, 1)
    lg_font = _q(20, bold=True)
    lg_x = panel.right - 170
    lg_y = panel.y + 20
    cx = lg_x + 58
    cy = lg_y + 36
    pygame.draw.circle(screen, (170, 210, 235), (cx, cy), 24, 2)
    pygame.draw.line(screen, (170, 210, 235), (cx, cy - 24), (cx, cy + 24), 2)
    pygame.draw.line(screen, (170, 210, 235), (cx - 24, cy), (cx + 24, cy), 2)
    _r(screen, lg_font, "N", (235, 235, 235), (0, 0, 0), (cx - 7, cy - 41))
    _r(screen, lg_font, "S", (235, 235, 235), (0, 0, 0), (cx - 7, cy + 24))
    _r(screen, lg_font, "W", (235, 235, 235), (0, 0, 0), (cx - 41, cy - 10))
    _r(screen, lg_font, "E", (235, 235, 235), (0, 0, 0), (cx + 25, cy - 10))
    leg_font = _q(18, bold=True)
    u = pygame.Rect(lg_x, lg_y + 82, 24, 18)
    pygame.draw.rect(screen, (68, 78, 88), u)
    pygame.draw.rect(screen, (0, 0, 0), u, 2)
    _r(
        screen,
        leg_font,
        tr(game.lang, "map.unexplored"),
        (220, 220, 220),
        (0, 0, 0),
        (u.right + 10, u.y - 2),
    )
    c = pygame.Rect(lg_x, lg_y + 110, 24, 18)
    pygame.draw.rect(screen, (30, 62, 86), c)
    pygame.draw.rect(screen, (170, 210, 235), c, 2)
    b = pygame.Rect(0, 0, 8, 8)
    b.center = c.center
    pygame.draw.rect(screen, (45, 155, 255), b)
    _r(
        screen,
        leg_font,
        tr(game.lang, "map.current"),
        (220, 220, 220),
        (0, 0, 0),
        (c.right + 10, c.y - 2),
    )
    screen.set_clip(old_clip)


def draw_blackjack(game, screen):
    if getattr(game, "ui_mode", None) != "blackjack":
        return
    st = getattr(game, "blackjack_ui_state", {}) or {}
    player = st.get("player", {}) or {}
    dealer = st.get("dealer", {}) or {}
    narrative = st.get("narrative", {}) or {}
    finished = bool(st.get("finished", False))
    selected = int(getattr(game, "blackjack_ui_selected", 0))
    panel = pygame.Rect(
        screen.get_width() // 8,
        screen.get_height() // 8,
        screen.get_width() * 3 // 4,
        screen.get_height() * 3 // 4,
    )
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 130))
    screen.blit(shade, (0, 0))
    pygame.draw.rect(screen, (12, 18, 30), panel, border_radius=10)
    pygame.draw.rect(screen, (180, 220, 255), panel, 2, border_radius=10)
    title_font = _q(24, bold=True)
    body_font = _q(17)
    small_font = _q(15)
    _r(
        screen,
        title_font,
        tr(game.lang, "blackjack.title"),
        (245, 245, 245),
        (0, 0, 0),
        (panel.x + 20, panel.y + 16),
        thickness=2,
    )
    bet = int(st.get("bet", 0) or 0)
    payout = int(st.get("payout", 0) or 0)
    left_money = int(getattr(game, "money", 0))
    _r(
        screen,
        small_font,
        f"{tr(game.lang,'blackjack.bet')}: {bet}",
        (210, 230, 245),
        (0, 0, 0),
        (panel.right - 180, panel.y + 22),
        thickness=2,
    )
    _r(
        screen,
        small_font,
        f"{tr(game.lang,'blackjack.payout')}: {payout}",
        (210, 230, 245),
        (0, 0, 0),
        (panel.right - 180, panel.y + 46),
        thickness=2,
    )
    _r(
        screen,
        small_font,
        f"{tr(game.lang,'blackjack.left_money')}: {left_money}",
        (210, 230, 245),
        (0, 0, 0),
        (panel.right - 180, panel.y + 70),
        thickness=2,
    )
    y0 = panel.y + 78

    def _fmt_cards(cards):
        suit_map = {"H": "H", "D": "D", "C": "C", "S": "S", "?": "?"}
        out = []
        for card in cards or []:
            try:
                rank, suit = card
            except Exception:
                out.append(str(card))
                continue
            out.append(
                f"{rank}{suit_map.get(str(suit),str(suit)[:1]if str(suit)else'?')}"
            )
        return ", ".join(out)

    dealer_cards_text = _fmt_cards(dealer.get("cards", []))
    if (
        not finished
        and len(dealer.get("cards", [])) > 1
        and (dealer.get("cards", [None, None])[1] == ("?", "?"))
    ):
        dealer_cards_text = f"{dealer_cards_text}, [{tr(game.lang,'blackjack.hidden')}]"
    _r(
        screen,
        body_font,
        f"{tr(game.lang,'blackjack.dealer')}: {dealer_cards_text}",
        (235, 235, 235),
        (0, 0, 0),
        (panel.x + 22, y0),
        thickness=2,
    )
    dealer_value = dealer.get("value", None)
    dealer_value_text = "?" if dealer_value is None else str(dealer_value)
    _r(
        screen,
        body_font,
        f"{tr(game.lang,'blackjack.dealer_value')}: {dealer_value_text}",
        (200, 220, 240),
        (0, 0, 0),
        (panel.x + 22, y0 + 26),
        thickness=2,
    )
    _r(
        screen,
        body_font,
        f"{tr(game.lang,'blackjack.you')}: {_fmt_cards(player.get('cards',[]))}",
        (245, 245, 220),
        (0, 0, 0),
        (panel.x + 22, y0 + 70),
        thickness=2,
    )
    _r(
        screen,
        body_font,
        f"{tr(game.lang,'blackjack.your_value')}: {player.get('value',0)}",
        (245, 245, 220),
        (0, 0, 0),
        (panel.x + 22, y0 + 96),
        thickness=2,
    )
    reaction = narrative.get("reaction", "")
    final_comment = narrative.get("final_comment", "")
    _r(
        screen,
        small_font,
        f"{tr(game.lang,'blackjack.reaction')}: {reaction}",
        (200, 235, 220),
        (0, 0, 0),
        (panel.x + 22, y0 + 140),
        thickness=2,
    )
    if finished:
        _r(
            screen,
            small_font,
            f"{tr(game.lang,'blackjack.result')}: {st.get('result','')}",
            (255, 226, 160),
            (0, 0, 0),
            (panel.x + 22, y0 + 170),
            thickness=2,
        )
        _r(
            screen,
            small_font,
            f"{tr(game.lang,'blackjack.comment')}: {final_comment}",
            (255, 226, 160),
            (0, 0, 0),
            (panel.x + 22, y0 + 196),
            thickness=2,
        )
    options = (
        [
            tr(game.lang, "blackjack.hit"),
            tr(game.lang, "blackjack.stand"),
            tr(game.lang, "blackjack.leave"),
        ]
        if not finished
        else [tr(game.lang, "blackjack.again"), tr(game.lang, "blackjack.leave")]
    )
    oy = panel.bottom - 92
    ox = panel.x + 22
    for i, label in enumerate(options):
        rect = pygame.Rect(ox + i * 160, oy, 140, 36)
        _s(screen, rect, selected=i == selected)
        color = (255, 247, 170) if i == selected else (230, 230, 230)
        _r(
            screen,
            body_font,
            label,
            color,
            (0, 0, 0),
            (rect.x + 18, rect.y + 8),
            thickness=2,
        )
    _r(
        screen,
        small_font,
        tr(game.lang, "blackjack.hint"),
        (180, 205, 225),
        (0, 0, 0),
        (panel.x + 22, panel.bottom - 34),
        thickness=2,
    )


def draw_blackjack_bet(game, screen):
    if getattr(game, "ui_mode", None) != "blackjack_bet":
        return
    panel = pygame.Rect(
        screen.get_width() // 6,
        screen.get_height() // 4,
        screen.get_width() * 2 // 3,
        screen.get_height() // 3,
    )
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 130))
    screen.blit(shade, (0, 0))
    pygame.draw.rect(screen, (12, 18, 30), panel, border_radius=10)
    pygame.draw.rect(screen, (180, 220, 255), panel, 2, border_radius=10)
    title_font = _q(24, bold=True)
    body_font = _q(18)
    _r(
        screen,
        title_font,
        tr(game.lang, "blackjack.session_title"),
        (245, 245, 245),
        (0, 0, 0),
        (panel.x + 20, panel.y + 16),
        thickness=2,
    )
    _r(
        screen,
        body_font,
        tr(game.lang, "blackjack.session_prompt"),
        (225, 235, 245),
        (0, 0, 0),
        (panel.x + 20, panel.y + 62),
        thickness=2,
    )
    _r(
        screen,
        body_font,
        tr(game.lang, "blackjack.session_money", money=int(getattr(game, "money", 0))),
        (200, 220, 240),
        (0, 0, 0),
        (panel.x + 20, panel.y + 90),
        thickness=2,
    )
    value = getattr(game, "blackjack_bet_input", "") or ""
    box = pygame.Rect(panel.x + 20, panel.y + 125, panel.width - 40, 42)
    _s(screen, box, selected=True)
    _r(
        screen,
        body_font,
        value if value else "_",
        (255, 247, 170),
        (0, 0, 0),
        (box.x + 10, box.y + 10),
        thickness=2,
    )
    err = getattr(game, "blackjack_bet_error", "")
    if err == "invalid":
        _r(
            screen,
            body_font,
            tr(game.lang, "blackjack.session_err_invalid"),
            (255, 180, 180),
            (0, 0, 0),
            (panel.x + 20, panel.y + 176),
            thickness=2,
        )
    elif err == "range":
        _r(
            screen,
            body_font,
            tr(game.lang, "blackjack.session_err_range"),
            (255, 180, 180),
            (0, 0, 0),
            (panel.x + 20, panel.y + 176),
            thickness=2,
        )
    _r(
        screen,
        body_font,
        tr(game.lang, "blackjack.session_hint"),
        (180, 205, 225),
        (0, 0, 0),
        (panel.x + 20, panel.bottom - 34),
        thickness=2,
    )


def draw_shop(game, screen):
    if game.ui_mode != "shop":
        return
    panel = pygame.Rect(
        screen.get_width() // 10,
        screen.get_height() // 10,
        screen.get_width() * 8 // 10,
        screen.get_height() * 8 // 10,
    )
    pygame.draw.rect(screen, (30, 30, 40), panel)
    pygame.draw.rect(screen, (200, 200, 200), panel, 2)
    font = _q(16)
    font2 = _q(14)
    title = font.render(tr(game.lang, "shop.title"), True, (255, 255, 255))
    screen.blit(title, (panel.x + 12, panel.y + 12))
    money = font2.render(
        f"{tr(game.lang,'label.robux')}: {game.money}", True, (200, 200, 200)
    )
    screen.blit(money, (panel.right - money.get_width() - 12, panel.y + 14))
    cats = (
        game.get_shop_categories() if hasattr(game, "get_shop_categories") else ["all"]
    )
    cat_y = panel.y + 36
    cat_x = panel.x + 16
    for cat in cats:
        label = tr(game.lang, f"shop.cat.{cat}")
        if label == f"shop.cat.{cat}":
            label = cat
        surf = font2.render(label, True, (220, 220, 220))
        rect = pygame.Rect(
            cat_x - 6, cat_y - 2, surf.get_width() + 12, font2.get_height() + 6
        )
        pygame.draw.rect(screen, (180, 180, 180), rect, 1, border_radius=4)
        if cat == getattr(game, "shop_category", "all"):
            pygame.draw.rect(screen, _l(), rect, 2, border_radius=4)
        screen.blit(surf, (cat_x, cat_y))
        cat_x += surf.get_width() + 16
    y = panel.y + 62
    if not game.shop_items:
        empty = font2.render(tr(game.lang, "shop.empty"), True, (220, 220, 220))
        screen.blit(empty, (panel.x + 24, y))
    else:
        for i, item in enumerate(game.shop_items):
            color = (255, 255, 0) if i == game.shop_selected else (230, 230, 230)
            line = f"{_u(game,item['name'])} - {item['price']} {tr(game.lang,'label.robux')}"
            surf = font2.render(line, True, color)
            rect = pygame.Rect(
                panel.x + 16, y - 2, panel.width - 32, font2.get_height() + 4
            )
            if i == game.shop_selected:
                pygame.draw.rect(screen, _l(), rect, 2, border_radius=4)
            screen.blit(surf, (panel.x + 24, y))
            y += font2.get_height() + 6
    hint = font2.render(tr(game.lang, "shop.hint"), True, (200, 200, 200))
    screen.blit(hint, (panel.x + 20, panel.bottom - 24))


def draw_death_menu(game, screen):
    if getattr(game, "ui_mode", None) != "death_menu":
        return
    dim = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    dim.fill((0, 0, 0, 150))
    screen.blit(dim, (0, 0))
    font_title = _q(24, bold=True)
    font = _q(16)
    menu_w = min(680, screen.get_width() - 120)
    menu_h = 240
    panel = pygame.Rect(
        (screen.get_width() - menu_w) // 2,
        (screen.get_height() - menu_h) // 2,
        menu_w,
        menu_h,
    )
    pygame.draw.rect(screen, (12, 18, 30), panel)
    pygame.draw.rect(screen, (200, 220, 240), panel, 2)
    title = "You Died"
    ts = font_title.render(title, True, (255, 220, 220))
    screen.blit(ts, (panel.centerx - ts.get_width() // 2, panel.y + 20))
    if getattr(game, "death_no_save_notice", ""):
        msg = game.death_no_save_notice
        ms = font.render(msg, True, (230, 230, 230))
        screen.blit(ms, (panel.centerx - ms.get_width() // 2, panel.y + 96))
        ok_rect = pygame.Rect(
            panel.x + panel.width // 2 - 90, panel.bottom - 54, 180, 34
        )
        pygame.draw.rect(screen, (55, 55, 55), ok_rect, border_radius=4)
        pygame.draw.rect(screen, (165, 165, 165), ok_rect, 2, border_radius=4)
        _r(
            screen,
            font,
            "ok",
            (230, 230, 230),
            (0, 0, 0),
            (ok_rect.centerx - 10, ok_rect.y + 8),
            thickness=2,
        )
        return
    if getattr(game, "chase_death_pending", False):
        options = [tr(game.lang, "chase.return_to_campfire")]
    else:
        options = ["revive, but lose 50% of your robux", "return to last save slot"]
    row_h = 36
    y = panel.y + 96
    selected = max(0, min(len(options) - 1, int(getattr(game, "death_menu_selected", 0))))
    for i, text in enumerate(options):
        rect = pygame.Rect(panel.x + 24, y + i * (row_h + 10), panel.width - 48, row_h)
        _s(screen, rect, selected=i == selected)
        color = (255, 247, 170) if i == selected else (230, 230, 230)
        _r(
            screen,
            font,
            _t(font, text, rect.width - 14),
            color,
            (0, 0, 0),
            (rect.x + 8, rect.y + 8),
            thickness=2,
        )


def draw_level_stat_choice(game, screen):
    if getattr(game, "ui_mode", None) != "level_stat_choice":
        return
    options = (
        game.get_level_stat_options() if hasattr(game, "get_level_stat_options") else []
    )
    if not options:
        return
    font = _q(20, bold=True)
    font2 = _q(18)
    box_w = min(760, screen.get_width() - 80)
    box_h = min(460, screen.get_height() - 100)
    box = pygame.Rect(
        (screen.get_width() - box_w) // 2,
        (screen.get_height() - box_h) // 2,
        box_w,
        box_h,
    )
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))
    screen.blit(shade, (0, 0))
    pygame.draw.rect(screen, (10, 24, 40), box, border_radius=10)
    pygame.draw.rect(screen, (180, 225, 255), box, 2, border_radius=10)
    title = tr(game.lang, "level_stat.title")
    sub = tr(
        game.lang, "level_stat.pending", count=getattr(game, "level_stat_pending", 0)
    )
    _r(
        screen,
        font,
        title,
        (235, 245, 255),
        (0, 0, 0),
        (box.x + 20, box.y + 18),
        thickness=2,
    )
    _r(
        screen,
        font2,
        sub,
        (190, 220, 245),
        (255, 255, 255),
        (box.x + 20, box.y + 50),
        thickness=2,
    )
    y = box.y + 95
    selected = int(getattr(game, "level_stat_selected", 0)) % len(options)
    for i, op in enumerate(options):
        line = tr(
            game.lang,
            "level_stat.row",
            name=op.get("name", ""),
            value=op.get("value", 0),
        )
        rect = pygame.Rect(box.x + 16, y - 2, box.width - 32, font2.get_height() + 10)
        _s(screen, rect, selected=i == selected)
        color = (255, 247, 170) if i == selected else (230, 230, 230)
        _r(screen, font2, line, color, (0, 0, 0), (box.x + 24, y), thickness=2)
        y += font2.get_height() + 14
    hint = tr(game.lang, "level_stat.hint")
    _r(
        screen,
        font2,
        hint,
        (180, 205, 225),
        (255, 255, 255),
        (box.x + 20, box.bottom - 34),
        thickness=2,
    )


def _draw_world_campfires(game, screen, cam_px, cam_py, tile_w, tile_h):
    global _CAMPFIRE_ASSET_MISSING_REPORTED

    definitions = list(getattr(getattr(game, "map", None), "campfires", []) or [])
    if not definitions:
        return
    activated = set(getattr(game, "activated_campfires", set()) or set())
    now = pygame.time.get_ticks() / 1000.0
    base_size = max(28, int(min(tile_w, tile_h) * 0.86))
    base_image = _b("campfire_nobg.png", (base_size, base_size))
    if base_image is None and not _CAMPFIRE_ASSET_MISSING_REPORTED:
        print("[campfire] asset missing: campfire_nobg.png; using placeholder")
        _CAMPFIRE_ASSET_MISSING_REPORTED = True
    prompt_font = _q(12, bold=True)
    for definition in definitions:
        x = int(definition.get("x", -1))
        y = int(definition.get("y", -1))
        draw_x = int(x * tile_w - cam_px + (tile_w - base_size) / 2)
        draw_y = int(y * tile_h - cam_py + (tile_h - base_size) / 2)
        lit = str(definition.get("id", "")) in activated
        if lit:
            pulse = 0.5 + 0.5 * math.sin(now * 5.5 + x * 0.7)
            glow_size = int(base_size * (1.35 + pulse * 0.18))
            glow = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
            pygame.draw.circle(
                glow,
                (255, 150, 45, int(48 + pulse * 34)),
                (glow_size // 2, glow_size // 2),
                glow_size // 2,
            )
            screen.blit(
                glow,
                (
                    draw_x + base_size // 2 - glow_size // 2,
                    draw_y + base_size // 2 - glow_size // 2,
                ),
            )
            draw_y -= int(round(pulse * 2.0))
        if base_image is not None:
            image = base_image.copy()
            if not lit:
                image.fill((62, 66, 72, 185), special_flags=pygame.BLEND_RGBA_MULT)
            screen.blit(image, (draw_x, draw_y))
        else:
            color = (245, 145, 45) if lit else (75, 82, 88)
            pygame.draw.polygon(
                screen,
                color,
                [
                    (draw_x + base_size // 2, draw_y + 4),
                    (draw_x + base_size - 7, draw_y + base_size - 6),
                    (draw_x + 7, draw_y + base_size - 6),
                ],
            )
        distance = abs(int(game.player.x) - x) + abs(int(game.player.y) - y)
        if distance <= 1 and not lit:
            prompt = prompt_font.render("E", True, (255, 240, 165))
            prompt_bg = pygame.Rect(0, 0, prompt.get_width() + 10, prompt.get_height() + 4)
            prompt_bg.center = (draw_x + base_size // 2, draw_y - 6)
            pygame.draw.rect(screen, (7, 14, 20), prompt_bg, border_radius=4)
            pygame.draw.rect(screen, (230, 190, 95), prompt_bg, 1, border_radius=4)
            screen.blit(prompt, (prompt_bg.centerx - prompt.get_width() // 2, prompt_bg.y + 2))


def _draw_chase_transition(game, screen, cam_px, cam_py, tile_w, tile_h):
    chase = game.chase_controller
    state = chase.state
    config = chase.config
    phase = state.get("phase")
    campfire = config.get("campfire", [7, 5])
    camp_size = int(tile_w * 2.2)
    camp_img = _b("campfire_nobg.png", (camp_size, camp_size))
    camp_x = int(float(campfire[0]) * tile_w - cam_px - (camp_size - tile_w) / 2)
    camp_y = int(float(campfire[1]) * tile_h - cam_py - (camp_size - tile_h) / 2)
    if camp_img:
        screen.blit(camp_img, (camp_x, camp_y))
    else:
        pygame.draw.circle(
            screen,
            (240, 135, 55),
            (camp_x + camp_size // 2, camp_y + camp_size // 2),
            max(8, camp_size // 5),
        )
    distance = abs(int(game.player.x) - int(campfire[0])) + abs(
        int(game.player.y) - int(campfire[1])
    )
    if distance <= 1 and not state.get("forced_run_active"):
        font = _q(16, bold=True)
        label = font.render(tr(game.lang, "chase.campfire_prompt"), True, (255, 235, 170))
        screen.blit(label, (camp_x + camp_size // 2 - label.get_width() // 2, camp_y - 8))

    if state.get("monster_released"):
        monster_size = max(1, int(round(tile_h * 11)))
        monster_img = _b("头像_敌人_女妖河谷的拂哀菈_nobg.png", (monster_size, monster_size))
        monster_x = int(float(state.get("monster_x", 0.0)) * tile_w - cam_px - monster_size)
        monster_y = int(-cam_py)
        if monster_img:
            screen.blit(monster_img, (monster_x, monster_y))
        else:
            pygame.draw.rect(
                screen,
                (18, 18, 22),
                (monster_x, monster_y, monster_size, monster_size),
            )

    warning_timer = float(state.get("warning_timer", 0.0) or 0.0)
    if warning_timer > 0 and int(warning_timer / 0.2) % 2 == 0:
        title_font = _q(46, bold=True)
        hint_font = _q(24, bold=True)
        title = tr(game.lang, "chase.escape_warning")
        hint = tr(game.lang, "chase.escape_hint")
        title_pos = (
            screen.get_width() // 2 - title_font.size(title)[0] // 2,
            screen.get_height() // 2 - 58,
        )
        hint_pos = (
            screen.get_width() // 2 - hint_font.size(hint)[0] // 2,
            screen.get_height() // 2 + 4,
        )
        _r(screen, title_font, title, (220, 35, 35), (255, 255, 255), title_pos, 3)
        _r(screen, hint_font, hint, (220, 35, 35), (255, 255, 255), hint_pos, 2)

    if phase in {"PNG_SCENE", "MUSIC_OUTRO"}:
        scene = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        if phase == "PNG_SCENE":
            alpha = 255
        else:
            outro = config.get("outro_segment", [153.0, 169.2])
            duration = max(0.1, float(outro[1]) - float(outro[0]))
            alpha = int(210 + 45 * min(1.0, float(state.get("scene_timer", 0.0)) / duration))
        scene.fill((0, 0, 0, alpha))
        screen.blit(scene, (0, 0))
    _draw_chase_progress(game, screen)


def _draw_chase_progress(game, screen):
    progress = game.chase_controller.get_spatial_progress(game)
    if not progress or not progress.get("visible", False):
        return
    alpha = max(0, min(255, int(255 * float(progress.get("alpha", 1.0)))))
    panel_w = min(720, max(420, int(screen.get_width() * 0.56)))
    panel_h = 64
    panel = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
    panel.fill((5, 12, 19, int(205 * alpha / 255)))
    bar = pygame.Rect(54, 15, panel_w - 108, 12)
    flashing = bool(progress.get("danger")) and (pygame.time.get_ticks() // 180) % 2 == 0
    border_color = (245, 55, 55) if flashing else (150, 195, 220)
    pygame.draw.rect(panel, (20, 34, 44, alpha), bar, border_radius=5)
    pygame.draw.rect(panel, (*border_color, alpha), bar, 2, border_radius=5)
    inner = bar.inflate(-4, -4)
    fill_w = int(inner.width * float(progress.get("player_progress", 0.0)))
    if fill_w > 0:
        pygame.draw.rect(
            panel, (45, 125, 190, int(150 * alpha / 255)),
            (inner.x, inner.y, fill_w, inner.height), border_radius=3,
        )

    def marker_x(value):
        return bar.x + int(bar.width * max(0.0, min(1.0, float(value))))

    player_x = marker_x(progress.get("player_progress", 0.0))
    player_color = (245, 55, 55) if flashing else (65, 165, 255)
    pygame.draw.polygon(
        panel,
        (*player_color, alpha),
        [(player_x, 7), (player_x - 6, 14), (player_x + 6, 14)],
    )
    if progress.get("monster_visible"):
        monster_x = marker_x(progress.get("monster_progress", 0.0))
        pygame.draw.polygon(
            panel,
            (235, 55, 55, alpha),
            [(monster_x, 29), (monster_x - 6, 22), (monster_x + 6, 22)],
        )

    font = _q(15, bold=True)
    small = _q(13, bold=True)
    start = small.render("起點", True, (190, 215, 230))
    end = small.render("終點", True, (190, 215, 230))
    detail = font.render(
        f"進度 {float(progress.get('completion_percent', 0.0)):.1f}%　"
        f"距離終點 {int(progress.get('remaining_tiles', 0))} 格",
        True,
        (225, 238, 245),
    )
    start.set_alpha(alpha)
    end.set_alpha(alpha)
    detail.set_alpha(alpha)
    panel.blit(start, (8, 10))
    panel.blit(end, (panel_w - end.get_width() - 8, 10))
    panel.blit(detail, ((panel_w - detail.get_width()) // 2, 37))
    screen.blit(panel, ((screen.get_width() - panel_w) // 2, 12))


def _draw_settlement_roofs(game, screen, cam_px, cam_py, tile_w, tile_h):
    roofs = getattr(game.map, "roofs", ())
    if not roofs:
        return
    from ..world.settlement import contains, roof_tile

    viewport = screen.get_rect()
    size = (math.ceil(tile_w), math.ceil(tile_h))
    for roof in roofs:
        bounds = roof["bounds"]
        if contains(bounds, game.player.x, game.player.y):
            continue
        left, top, right, bottom = bounds
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                pos = (round(x * tile_w - cam_px), round(y * tile_h - cam_py))
                if not viewport.colliderect(pygame.Rect(pos, size)):
                    continue
                sprite = _c("new_ritc_roofs.json", roof_tile(bounds, x, y), size)
                if sprite is not None:
                    screen.blit(sprite, pos)


def draw(game, screen):
    screen.fill((0, 0, 0))
    chase = getattr(game, "chase_controller", None)
    chase_wide = bool(
        chase
        and chase.is_chase_map(game)
    )
    if chase_wide:
        map_view_w = 33
        map_view_h = 11
        tile_w = screen.get_width() / map_view_w
        tile_h = tile_w
    else:
        map_view_w = VIEWPORT
        map_view_h = VIEWPORT
        tile_w = TILE_SIZE
        tile_h = TILE_SIZE
    view_w_px = map_view_w * tile_w
    view_h_px = map_view_h * tile_h
    draw_tile_w = max(1, int(math.ceil(tile_w)))
    draw_tile_h = max(1, int(math.ceil(tile_h)))
    if hasattr(game, "get_player_draw_pos"):
        px, py = game.get_player_draw_pos()
    else:
        px, py = (game.player.x, game.player.y)
    if chase_wide:
        cam_px = px * tile_w + tile_w / 2 - view_w_px * (2 / 3)
    else:
        cam_px = px * tile_w + tile_w / 2 - view_w_px / 2
    cam_py = py * tile_h + tile_h / 2 - view_h_px / 2
    max_cam_px = max(0, game.map.w * tile_w - view_w_px)
    max_cam_py = max(0, game.map.h * tile_h - view_h_px)
    cam_px = clamp(cam_px, 0, max_cam_px)
    cam_py = clamp(cam_py, 0, max_cam_py)
    if chase_wide and game.map.h <= map_view_h:
        world_area_h = max(0, screen.get_height() - TILE_SIZE)
        cam_py = -max(0.0, (world_area_h - game.map.h * tile_h) / 2)
    left = int(cam_px // tile_w)
    top = int(cam_py // tile_h)
    offset_x = -(cam_px - left * tile_w)
    offset_y = -(cam_py - top * tile_h)
    portal_set = set()
    if getattr(game.map, "portals", None):
        for p in game.map.portals:
            if isinstance(p, dict) and p.get("visible", True):
                portal_set.add((p.get("x"), p.get("y")))
    def _area_rect(area):
        if not isinstance(area, dict):
            return None
        corners = area.get("corners")
        if isinstance(corners, list) and len(corners) >= 4:
            xs = []
            ys = []
            for point in corners:
                if not isinstance(point, (list, tuple)) or len(point) < 2:
                    continue
                try:
                    xs.append(int(point[0]))
                    ys.append(int(point[1]))
                except Exception:
                    continue
            if xs and ys:
                return (min(xs), min(ys), max(xs), max(ys))
        try:
            return (
                int(area.get("x1")),
                int(area.get("y1")),
                int(area.get("x2")),
                int(area.get("y2")),
            )
        except Exception:
            return None

    mission_target_map = {}
    show_data_targets = False
    show_terminal_targets = False
    active_item_targets = set()
    mission_area_targets = []
    if hasattr(game, "get_active_missions"):
        for mission in game.get_active_missions():
            if not isinstance(mission, dict):
                continue
            for obj in mission.get("objectives", []) or []:
                if not isinstance(obj, dict) or obj.get("done"):
                    continue
                typ = str(obj.get("type", "")).strip().upper()
                if typ in {"CD", "COLLECT_DATA"}:
                    show_data_targets = True
                elif typ in {"UD", "UPLOAD_DATA"}:
                    show_terminal_targets = True
                elif typ in {"CI", "COLLECT_ITEM"}:
                    item_id = str(obj.get("item_id") or obj.get("target_id") or "").strip()
                    if item_id:
                        active_item_targets.add(item_id)
                area = obj.get("area")
                obj_map = str(obj.get("map") or obj.get("target_map") or "").strip()
                current_map = str(getattr(game.map, "name", "") or "").strip()
                rect = _area_rect(area)
                if (
                    typ in {"SA", "CD", "UD", "SURVEY_AREA", "STAY_AREA", "COLLECT_DATA", "UPLOAD_DATA"}
                    and rect
                    and obj_map
                    and (obj_map == current_map or obj_map.removesuffix(".json") == current_map.removesuffix(".json"))
                ):
                    try:
                        mission_area_targets.append(
                            (
                                int(rect[0]),
                                int(rect[1]),
                                int(rect[2]),
                                int(rect[3]),
                                typ,
                            )
                        )
                    except Exception:
                        pass
    for target in getattr(game.map, "mission_targets", []) or []:
        if not isinstance(target, dict):
            continue
        try:
            mission_target_map[int(target.get("x", -1)), int(target.get("y", -1))] = (
                target
            )
        except Exception:
            continue
    tiles_x = map_view_w + 2
    tiles_y = map_view_h + 2
    for y in range(tiles_y):
        for x in range(tiles_x):
            mx, my = (left + x, top + y)
            if 0 <= mx < game.map.w and 0 <= my < game.map.h:
                bt = game.map.get_block(mx, my)
                color = _m(bt)
                tile_x = x * tile_w + offset_x
                tile_y = y * tile_h + offset_y
                tile_draw_x = int(round(tile_x))
                tile_draw_y = int(round(tile_y))
                pygame.draw.rect(
                    screen,
                    color,
                    pygame.Rect(tile_draw_x, tile_draw_y, draw_tile_w, draw_tile_h),
                )
                if bt == "04":
                    t = pygame.time.get_ticks() / 1000.0
                    alpha = int(120 + 80 * (0.5 + 0.5 * math.sin(t * 2.0)))
                    overlay = pygame.Surface((draw_tile_w, draw_tile_h), pygame.SRCALPHA)
                    overlay.fill((255, 230, 120, alpha))
                    screen.blit(overlay, (tile_draw_x, tile_draw_y))
                bt_meta = blocktypes.get(bt, {})
                bt_img = bt_meta.get("image")
                if bt_img:
                    draw_scale = _a(blocktypes.get(bt, {}))
                    size = (
                        max(1, int(tile_w * draw_scale)),
                        max(1, int(tile_h * draw_scale)),
                    )
                    img = _b(bt_img, size)
                    if img:
                        ox = int(round(tile_x + (tile_w - size[0]) / 2))
                        oy = int(round(tile_y + (tile_h - size[1]) / 2))
                        screen.blit(img, (ox, oy))
                else:
                    tileset_json_name = bt_meta.get("tileset_json")
                    tileset_ref = bt_meta.get("tileset_ref")
                    if tileset_json_name and tileset_ref:
                        draw_scale = _a(bt_meta)
                        size = (
                            max(1, int(tile_w * draw_scale)),
                            max(1, int(tile_h * draw_scale)),
                        )
                        img = _c(
                            tileset_json_name,
                            tileset_ref,
                            size,
                            _tile_rotation(bt_meta),
                        )
                        if img:
                            ox = int(round(tile_x + (tile_w - size[0]) / 2))
                            oy = int(round(tile_y + (tile_h - size[1]) / 2))
                            screen.blit(img, (ox, oy))
                if (mx, my) in portal_set:
                    overlay = pygame.Surface((draw_tile_w, draw_tile_h), pygame.SRCALPHA)
                    overlay.fill((180, 60, 220, 160))
                    screen.blit(overlay, (tile_draw_x, tile_draw_y))
                area_typ = None
                for x1, y1, x2, y2, typ in mission_area_targets:
                    if min(x1, x2) <= mx <= max(x1, x2) and min(y1, y2) <= my <= max(y1, y2):
                        area_typ = typ
                        break
                if area_typ:
                    pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 350.0)
                    alpha = int(40 + 45 * pulse)
                    outline = (255, 240, 150)
                    fill = (255, 225, 90, alpha)
                    if area_typ in {"UD", "UPLOAD_DATA"}:
                        outline = (210, 255, 235)
                        fill = (180, 255, 220, alpha)
                    overlay = pygame.Surface((draw_tile_w, draw_tile_h), pygame.SRCALPHA)
                    overlay.fill(fill)
                    screen.blit(overlay, (tile_draw_x, tile_draw_y))
                    edge_left = edge_right = edge_top = edge_bottom = False
                    for x1, y1, x2, y2, typ in mission_area_targets:
                        if typ != area_typ:
                            continue
                        left_bound = min(x1, x2)
                        right_bound = max(x1, x2)
                        top_bound = min(y1, y2)
                        bottom_bound = max(y1, y2)
                        if not (left_bound <= mx <= right_bound and top_bound <= my <= bottom_bound):
                            continue
                        edge_left = mx == left_bound
                        edge_right = mx == right_bound
                        edge_top = my == top_bound
                        edge_bottom = my == bottom_bound
                        break
                    if edge_left:
                        pygame.draw.line(screen, outline, (tile_draw_x + 1, tile_draw_y + 1), (tile_draw_x + 1, tile_draw_y + draw_tile_h - 2), 3)
                    if edge_right:
                        pygame.draw.line(screen, outline, (tile_draw_x + draw_tile_w - 2, tile_draw_y + 1), (tile_draw_x + draw_tile_w - 2, tile_draw_y + draw_tile_h - 2), 3)
                    if edge_top:
                        pygame.draw.line(screen, outline, (tile_draw_x + 1, tile_draw_y + 1), (tile_draw_x + draw_tile_w - 2, tile_draw_y + 1), 3)
                    if edge_bottom:
                        pygame.draw.line(screen, outline, (tile_draw_x + 1, tile_draw_y + draw_tile_h - 2), (tile_draw_x + draw_tile_w - 2, tile_draw_y + draw_tile_h - 2), 3)
                    if (edge_left or edge_right) and (edge_top or edge_bottom):
                        pygame.draw.circle(
                            screen,
                            outline,
                            (
                                tile_draw_x + (2 if edge_left else draw_tile_w - 3),
                                tile_draw_y + (2 if edge_top else draw_tile_h - 3),
                            ),
                            max(2, int(draw_tile_w // 8)),
                        )
                target = mission_target_map.get((mx, my))
                if target:
                    kind = str(target.get("kind", "")).strip().lower()
                    show_target = (
                        kind == "data"
                        and show_data_targets
                        or (kind == "terminal" and show_terminal_targets)
                        or (
                            kind in {"item", "collect_item"}
                            and str(target.get("item_id") or target.get("target_id") or "")
                            in active_item_targets
                        )
                    )
                    if show_target:
                        pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 350.0)
                        alpha = int(80 + 70 * pulse)
                        if kind == "data":
                            tint = (255, 235, 120, alpha)
                            edge = (255, 245, 170)
                        elif kind in {"item", "collect_item"}:
                            tint = (125, 210, 255, alpha)
                            edge = (165, 225, 255)
                        else:
                            tint = (180, 255, 220, alpha)
                            edge = (210, 255, 235)
                        overlay = pygame.Surface((draw_tile_w, draw_tile_h), pygame.SRCALPHA)
                        overlay.fill(tint)
                        screen.blit(overlay, (tile_draw_x, tile_draw_y))
                        pygame.draw.rect(
                            screen,
                            edge,
                            pygame.Rect(tile_draw_x + 1, tile_draw_y + 1, max(1, draw_tile_w - 2), max(1, draw_tile_h - 2)),
                            2,
                        )
    for x1, y1, x2, y2, typ in mission_area_targets:
        left_bound = min(x1, x2)
        right_bound = max(x1, x2)
        top_bound = min(y1, y2)
        bottom_bound = max(y1, y2)
        rect_left = left_bound * tile_w - cam_px
        rect_top = top_bound * tile_h - cam_py
        rect_right = (right_bound + 1) * tile_w - cam_px
        rect_bottom = (bottom_bound + 1) * tile_h - cam_py
        if rect_right <= 0 or rect_bottom <= 0 or rect_left >= view_w_px or rect_top >= view_h_px:
            continue
        outline = (255, 245, 170)
        if typ in {"UD", "UPLOAD_DATA"}:
            outline = (210, 255, 235)
        rect = pygame.Rect(
            int(rect_left),
            int(rect_top),
            max(1, int(rect_right - rect_left)),
            max(1, int(rect_bottom - rect_top)),
        )
        pygame.draw.rect(screen, outline, rect, 4)
    _draw_world_campfires(game, screen, cam_px, cam_py, tile_w, tile_h)
    view_rect = pygame.Rect(cam_px, cam_py, view_w_px, view_h_px)
    for ent in game.entities:
        ent_size = getattr(ent, "size", 1)
        ent_px = ent.x * tile_w
        ent_py = ent.y * tile_h
        ent_rect = pygame.Rect(ent_px, ent_py, ent_size * tile_w, ent_size * tile_h)
        if not ent_rect.colliderect(view_rect):
            continue
        if ent.eid == "player":
            ex, ey = (px, py)
        else:
            ex, ey = (ent.x, ent.y)
        ent_size = getattr(ent, "size", 1)
        cell_w = tile_w * ent_size
        cell_h = tile_h * ent_size
        sprite_w = max(8, int(cell_w * 0.84))
        sprite_h = max(8, int(cell_h * 0.84))
        draw_x = ex * tile_w - cam_px + (cell_w - sprite_w) / 2
        draw_y = ey * tile_h - cam_py + (cell_h - sprite_h) / 2
        size = (sprite_w, sprite_h)
        shadow_w = max(8, int(size[0] * 0.72))
        shadow_h = max(6, int(size[1] * 0.18))
        shadow = pygame.Surface((shadow_w, shadow_h), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 70), shadow.get_rect())
        shadow_x = int(draw_x + (size[0] - shadow_w) // 2)
        shadow_y = int(draw_y + size[1] - shadow_h // 2)
        screen.blit(shadow, (shadow_x, shadow_y))
        if ent.eid == "player":
            ent_def = {"image": player_data.get("image")}
        else:
            ent_def = mobs_data.get(ent.eid, None)
            if ent_def is None:
                ent_def = npc_data.get(ent.eid, {})
        img = _j(game, ent, ent_def, size)
        if img:
            screen.blit(img, (int(draw_x), int(draw_y)))
        else:
            if ent.eid == "player":
                color = (0, 0, 255)
            elif ent_def.get("ai_type") == "friendly":
                color = (255, 200, 0)
            else:
                color = (255, 0, 0)
            pygame.draw.rect(
                screen,
                color,
                (int(draw_x) + 4, int(draw_y) + 4, size[0] - 8, size[1] - 8),
            )
        is_hostile = ent.eid != "player" and ent_def.get("ai_type") == "hostile"
        tier = game.get_env_tier() if hasattr(game, "get_env_tier") else 0
        if is_hostile and tier > 0:
            star_size = max(4, int(min(size[0], size[1]) / 8))
            gap = max(2, star_size // 3)
            base_x = int(draw_x + size[0] - star_size - 2)
            base_y = int(draw_y + size[1] - star_size - 2)
            per_row = 3
            for si in range(tier):
                row = si // per_row
                col = si % per_row
                cx = base_x - col * (star_size + gap) + star_size // 2
                cy = base_y - row * (star_size + gap) + star_size // 2
                _o(screen, cx, cy, star_size // 2, (248, 222, 90), (255, 245, 180))
    _draw_settlement_roofs(game, screen, cam_px, cam_py, tile_w, tile_h)
    if chase and chase.is_chase_map(game):
        _draw_chase_transition(game, screen, cam_px, cam_py, tile_w, tile_h)
    _h(game, screen, cam_px, cam_py, tile_w, tile_h)
    minimap_rect = None
    if not (chase and chase.is_chase_map(game)):
        minimap_rect = _p(
            game, screen, cam_px, cam_py, view_w_px, view_h_px, mission_area_targets
        )
    tracking_lines = (
        game.get_tracking_summary_lines()
        if hasattr(game, "get_tracking_summary_lines")
        else []
    )
    if minimap_rect and tracking_lines:
        tfont = _q(13)
        line_h = tfont.get_height() + 4
        max_w = 0
        for line in tracking_lines:
            max_w = max(max_w, tfont.size(line)[0])
        box_w = max_w + 16
        box_h = len(tracking_lines) * line_h + 10
        box_x = minimap_rect.x
        box_y = minimap_rect.bottom + 8
        box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        box.fill((10, 16, 28, 210))
        screen.blit(box, (box_x, box_y))
        pygame.draw.rect(
            screen, (180, 210, 235), pygame.Rect(box_x, box_y, box_w, box_h), 1
        )
        yy = box_y + 5
        for line in tracking_lines:
            _r(
                screen,
                tfont,
                line,
                (230, 230, 230),
                (0, 0, 0),
                (box_x + 8, yy),
                thickness=1,
            )
            yy += line_h
    mission_upload = getattr(game, "mission_upload", None)
    if mission_upload:
        bar_w = min(screen.get_width() - 80, 420)
        bar_h = 18
        bar_x = (screen.get_width() - bar_w) // 2
        bar_y = screen.get_height() - bar_h - 26
        upload_font = _q(13)
        upload_box = pygame.Surface((bar_w, bar_h), pygame.SRCALPHA)
        upload_box.fill((15, 18, 28, 220))
        screen.blit(upload_box, (bar_x, bar_y))
        pygame.draw.rect(
            screen, (210, 235, 245), pygame.Rect(bar_x, bar_y, bar_w, bar_h), 1
        )
        started = float(mission_upload.get("started", 0.0) or 0.0)
        duration = max(1.0, float(mission_upload.get("duration", 1.0) or 1.0))
        progress = (
            max(0.0, min(1.0, (time.time() - started) / duration)) if started else 0.0
        )
        fill_w = max(0, int((bar_w - 4) * progress))
        if fill_w > 0:
            pygame.draw.rect(
                screen,
                (120, 230, 180),
                pygame.Rect(bar_x + 2, bar_y + 2, fill_w, bar_h - 4),
            )
        label = tr(game.lang, "msg.upload_started")
        if progress >= 1.0:
            label = tr(game.lang, "msg.upload_complete")
        _r(
            screen,
            upload_font,
            _t(upload_font, label, bar_w - 10),
            (245, 245, 245),
            (0, 0, 0),
            (bar_x + 6, bar_y - 18),
            thickness=1,
        )
    if getattr(game, "transition_active", False):
        t = game.transition_timer / max(game.transition_duration, 0.001)
        if t <= 0.5:
            alpha = int(255 * (t * 2))
        else:
            alpha = int(255 * (1 - (t - 0.5) * 2))
        s = pygame.Surface(screen.get_size())
        s.set_alpha(max(0, min(255, alpha)))
        s.fill((0, 0, 0))
        screen.blit(s, (0, 0))
    elif game.blackout:
        s = pygame.Surface(screen.get_size())
        s.set_alpha(game.black_alpha)
        s.fill((0, 0, 0))
        screen.blit(s, (0, 0))
    draw_tutorial_panel(game, screen)
    draw_messages(game, screen)
    draw_blackjack_bet(game, screen)
    draw_dialog(game, screen)
    draw_mission_board(game, screen)
    draw_story_timeline(game, screen)
    if getattr(game, "ui_mode", None) in ("mission_board", "story_timeline"):
        draw_messages(game, screen)
    draw_story_title_card(game, screen)
    draw_story_mission_card(game, screen)
    draw_blackjack(game, screen)
    draw_shop(game, screen)
    draw_interact_picker(game, screen)
    draw_death_menu(game, screen)
    draw_level_stat_choice(game, screen)
    if getattr(game, "banner", None):
        banner = game.banner
        now = time.time()
        age = now - banner.get("created", now)
        dur = banner.get("duration", 3.0)
        if age <= dur:
            alpha = int(255 * (1 - age / dur))
            text = banner.get("text", "")
            font = _q(20, bold=True)
            surf = font.render(text, True, (255, 255, 255))
            box_w = surf.get_width() + 40
            box_h = surf.get_height() + 20
            box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            box.fill((18, 60, 92, min(200, alpha)))
            x = screen.get_width() // 2 - box_w // 2
            y = screen.get_height() // 2 - box_h // 2
            screen.blit(box, (x, y))
            surf.set_alpha(alpha)
            screen.blit(surf, (x + 20, y + 10))
        else:
            game.banner = None
    if getattr(game, "map", None) is not None and game.map.name == "rogue":
        total = (
            1
            if game.rogue_is_boss
            else getattr(game, "rogue_cfg", {}).get("mob_limit_normal", 10)
        )
        left = game.count_hostile_mobs()
        text = f"mob left: {left}/{total}"
        font = _q(14)
        surf = font.render(text, True, (255, 255, 255))
        box_w = surf.get_width() + 20
        box_h = surf.get_height() + 10
        box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        box.fill((10, 12, 16, 200))
        x = screen.get_width() - box_w - 12
        y = 12
        screen.blit(box, (x, y))
        screen.blit(surf, (x + 10, y + 5))


def _ab(font, text, max_width):
    text = str(text or "")
    if not text:
        return [""]
    if font.size(text)[0] <= max_width:
        return [text]
    import re

    tokens = re.findall("\\s+|[^\\s]+", text)
    lines = []
    line = ""
    for token in tokens:
        if token.isspace() and (not line):
            continue
        test = line + token
        if font.size(test)[0] <= max_width:
            line = test
            continue
        if line:
            lines.append(line.rstrip())
            line = ""
        if token.isspace():
            continue
        piece = ""
        for ch in token:
            test_piece = piece + ch
            if font.size(test_piece)[0] <= max_width or not piece:
                piece = test_piece
            else:
                lines.append(piece.rstrip())
                piece = ch
        line = piece
    if line:
        lines.append(line.rstrip())
    return lines or [text]


def _ac(option, lang=None):
    if isinstance(option, dict):
        lang_l = str(lang or "").lower()
        preferred_keys = (
            ("text_zh", "label", "text", "title", "name", "caption", "option")
            if lang_l == "zh"
            else ("label", "text", "title", "name", "caption", "option", "text_zh")
        )
        for key in preferred_keys:
            value = option.get(key)
            if value not in (None, ""):
                return str(value)
        return str(option.get("id", ""))
    return str(option)


def _ad(game, attr_names, default=0):
    for name in attr_names:
        if hasattr(game, name):
            try:
                return int(getattr(game, name))
            except Exception:
                return default
    return default


def _ae(screen, rect, font, top_more=False, bottom_more=False):
    if top_more:
        _r(
            screen,
            font,
            "↑ More",
            (210, 225, 245),
            (0, 0, 0),
            (rect.right - 78, rect.y + 4),
            thickness=1,
        )
    if bottom_more:
        _r(
            screen,
            font,
            "↓ More",
            (210, 225, 245),
            (0, 0, 0),
            (rect.right - 78, rect.bottom - font.get_height() - 6),
            thickness=1,
        )


def _af(game, screen, rect, font):
    feedback = getattr(game, "mission_feedback", None) or {}
    if not isinstance(feedback, dict):
        return
    text = str(feedback.get("text", "") or "").strip()
    if not text:
        return
    created = float(feedback.get("created", 0.0) or 0.0)
    duration = max(0.1, float(feedback.get("duration", 2.5) or 2.5))
    if created and time.time() - created > duration:
        return
    box = pygame.Rect(rect.x + 12, rect.y + 12, rect.width - 24, font.get_height() + 12)
    pygame.draw.rect(screen, (20, 28, 42), box, border_radius=6)
    pygame.draw.rect(screen, (200, 220, 240), box, 1, border_radius=6)
    _r(
        screen,
        font,
        _t(font, text, box.width - 16),
        (255, 240, 180),
        (0, 0, 0),
        (box.x + 8, box.y + 6),
        thickness=1,
    )


def _ui_visible_range(total, selected, max_visible):
    if total <= max_visible:
        return (0, total)
    selected = max(0, min(total - 1, selected))
    half = max_visible // 2
    start = max(0, selected - half)
    start = min(start, total - max_visible)
    end = start + max_visible
    return (start, end)


def draw_interact_picker(game, screen):
    if game.ui_mode != "interact_pick":
        return
    candidates = list(getattr(game, "interact_candidates", []) or [])
    if not candidates:
        return
    font = _q(14)
    title_font = _q(15, bold=True)
    box_w = min(360, max(220, screen.get_width() // 3))
    max_visible = min(8, max(4, screen.get_height() // 72))
    row_h = font.get_height() + 8
    total_h = 34 + min(len(candidates), max_visible) * row_h + 14
    box_h = min(screen.get_height() - 80, total_h)
    x = screen.get_width() - box_w - 12
    y = screen.get_height() - box_h - 60
    box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    box.fill((10, 14, 24, 228))
    screen.blit(box, (x, y))
    pygame.draw.rect(
        screen, (180, 220, 255), pygame.Rect(x, y, box_w, box_h), 2, border_radius=6
    )
    _r(
        screen,
        title_font,
        "Choose NPC",
        (240, 240, 240),
        (0, 0, 0),
        (x + 10, y + 8),
        thickness=2,
    )
    selected = _ad(
        game, ("interact_selected", "dialog_selected", "mission_board_selected"), 0
    ) % len(candidates)
    scroll = int(getattr(game, "interact_scroll", 0) or 0)
    start, end = _ui_visible_range(len(candidates), selected, max_visible)
    start = max(0, min(start + scroll, max(0, len(candidates) - max_visible)))
    end = min(len(candidates), start + max_visible)
    yy = y + 30
    for i in range(start, end):
        eid = _ac(candidates[i], getattr(game, "lang", None))
        rect = pygame.Rect(x + 8, yy - 1, box_w - 16, row_h)
        _s(screen, rect, selected=i == selected)
        color = (255, 247, 170) if i == selected else (230, 230, 230)
        _r(
            screen,
            font,
            _t(font, eid, rect.width - 16),
            color,
            (0, 0, 0),
            (x + 14, yy + 2),
            thickness=2,
        )
        yy += row_h
    _ae(
        screen,
        pygame.Rect(x, y, box_w, box_h),
        font,
        top_more=start > 0,
        bottom_more=end < len(candidates),
    )


def draw_dialog(game, screen):
    if getattr(game, "ui_mode", None) != "dialog":
        return

    layout = _dialog_layout(screen)
    panel = layout["panel"]
    left = layout["left"]
    portrait_box = layout["portrait"]
    name_box = layout["name"]
    right = layout["right"]

    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 90))
    screen.blit(shade, (0, 0))

    pygame.draw.rect(screen, (12, 18, 30), panel, border_radius=12)
    pygame.draw.rect(screen, (180, 220, 255), panel, 2, border_radius=12)

    pygame.draw.rect(screen, (14, 22, 36), left, border_radius=10)
    pygame.draw.rect(screen, (120, 150, 180), left, 1, border_radius=10)

    portrait_frame = portrait_box.inflate(8, 8)
    pygame.draw.rect(screen, (10, 16, 26), portrait_frame, border_radius=10)
    pygame.draw.rect(screen, (180, 220, 255), portrait_frame, 1, border_radius=10)

    speaker_font = _q(16, bold=True)
    body_font = _q(15)
    opt_font = _q(14)

    title = str(
        getattr(game, "dialog_speaker_name", "")
        or getattr(game, "dialog_npc_name", "")
        or getattr(game, "dialog_title", "")
        or getattr(game, "active_npc", "")
        or "NPC"
    )

    npc_id = str(getattr(game, "active_npc", "") or "").strip()

    ent_def = {}
    if npc_id and hasattr(game, "get_entity_def"):
        try:
            ent_def = game.get_entity_def(npc_id) or {}
        except Exception:
            ent_def = {}

    portrait = _k(game, npc_id, ent_def, (portrait_box.width, portrait_box.height))

    if portrait is not None:
        px = portrait_box.centerx - portrait.get_width() // 2
        py = portrait_box.centery - portrait.get_height() // 2
        screen.blit(portrait, (px, py))
    else:
        label = _t(speaker_font, title or npc_id or "NPC", portrait_box.width - 12)
        _r(
            screen,
            speaker_font,
            label,
            (220, 230, 245),
            (0, 0, 0),
            (
                portrait_box.x + 8,
                portrait_box.centery - speaker_font.get_height() // 2,
            ),
            thickness=2,
        )

    name_lines = _ab(
        speaker_font, title or npc_id or "NPC", max(80, name_box.width - 8)
    )
    name_lines = name_lines[:2] or ["NPC"]

    name_h = len(name_lines) * (speaker_font.get_height() + 2)
    name_y = name_box.centery - name_h // 2

    for line in name_lines:
        text = _t(speaker_font, line, name_box.width - 8)
        text_w = speaker_font.size(text)[0]
        text_x = name_box.centerx - text_w // 2

        _r(
            screen,
            speaker_font,
            text,
            (255, 245, 200),
            (0, 0, 0),
            (text_x, name_y),
            thickness=2,
        )

        name_y += speaker_font.get_height() + 2

    node = _resolve_dialog_node(
        getattr(game, "dialog_data", None),
        getattr(game, "dialog_node", None),
    )

    text_source = getattr(game, "dialog_text_lines", None)

    if text_source is None:
        text_source = getattr(game, "dialog_lines", None)

    if text_source is None:
        text_source = getattr(game, "dialog_text", "")

    if not text_source:
        text_source = _dialog_node_lines(node, getattr(game, "lang", None))

    option_source = getattr(game, "dialog_options", None)

    if option_source is None:
        option_source = getattr(game, "dialog_responses", None)

    if option_source is None:
        option_source = getattr(game, "dialog_choices", None)

    if option_source is None:
        options = _dialog_node_options(node)
    elif isinstance(option_source, (list, tuple)):
        options = list(option_source)
    else:
        options = [option_source]

    body_width = max(120, right.width - 20)

    dialog_lines = []

    if isinstance(text_source, str):
        for part in text_source.splitlines() or [text_source]:
            dialog_lines.extend(_ab(body_font, part, body_width))
    else:
        for item in list(text_source or []):
            dialog_lines.extend(_ab(body_font, str(item), body_width))

    if not dialog_lines:
        dialog_lines = ["..."]

    opt_row_h = opt_font.get_height() + 8
    max_visible_options = 4

    option_rows = min(len(options), max_visible_options) if options else 0
    option_area_h = option_rows * opt_row_h + 18 if option_rows else 0

    text_top = right.y + 8
    text_bottom = right.bottom - option_area_h - 10
    line_h = body_font.get_height() + 4

    max_text_lines = max(1, (text_bottom - text_top) // line_h)

    text_scroll = int(getattr(game, "dialog_scroll", 0) or 0)
    text_scroll = max(0, min(text_scroll, max(0, len(dialog_lines) - max_text_lines)))
    setattr(game, "dialog_scroll", text_scroll)

    text_start = text_scroll
    text_end = min(len(dialog_lines), text_start + max_text_lines)

    yy = text_top

    for line in dialog_lines[text_start:text_end]:
        _r(
            screen,
            body_font,
            line,
            (240, 240, 240),
            (0, 0, 0),
            (right.x + 8, yy),
            thickness=2,
        )

        yy += line_h

    _ae(
        screen,
        right,
        body_font,
        top_more=text_start > 0,
        bottom_more=text_end < len(dialog_lines),
    )

    if not options:
        return

    selected = int(getattr(game, "dialog_selected", 0) or 0)
    selected = max(0, min(selected, len(options) - 1))
    setattr(game, "dialog_selected", selected)

    page = selected // max_visible_options
    start_opt = page * max_visible_options
    end_opt = min(len(options), start_opt + max_visible_options)

    visible_rows = end_opt - start_opt
    opt_top = right.bottom - visible_rows * opt_row_h - 10

    for i in range(start_opt, end_opt):
        opt = options[i]
        label = _ac(opt, getattr(game, "lang", None))

        rect = pygame.Rect(
            right.x + 4,
            opt_top + (i - start_opt) * opt_row_h,
            right.width - 8,
            opt_row_h - 2,
        )

        _s(screen, rect, selected=i == selected)

        color = (255, 247, 170) if i == selected else (230, 230, 230)

        _r(
            screen,
            opt_font,
            _t(opt_font, label, rect.width - 14),
            color,
            (0, 0, 0),
            (rect.x + 8, rect.y + 4),
            thickness=2,
        )

    option_view = pygame.Rect(
        right.x,
        opt_top,
        right.width,
        right.bottom - opt_top,
    )

    _ae(
        screen,
        option_view,
        opt_font,
        top_more=start_opt > 0,
        bottom_more=end_opt < len(options),
    )


def draw_mission_board(game, screen):
    if getattr(game, "ui_mode", None) not in ("mission_board", "objective"):
        return
    pad = 18
    panel = pygame.Rect(
        pad, pad, screen.get_width() - pad * 2, screen.get_height() - pad * 2
    )
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 100))
    screen.blit(shade, (0, 0))
    pygame.draw.rect(screen, (10, 18, 28), panel, border_radius=12)
    pygame.draw.rect(screen, (180, 220, 255), panel, 2, border_radius=12)
    title_font = _q(20, bold=True)
    body_font = _q(15)
    small_font = _q(13)
    _r(
        screen,
        title_font,
        tr(game.lang, "mission.board.title"),
        (245, 245, 250),
        (0, 0, 0),
        (panel.x + 18, panel.y + 14),
        thickness=2,
    )
    _af(game, screen, panel, body_font)
    entries = list(getattr(game, "mission_board_entries", []) or [])
    if not entries and hasattr(game, "get_mission_board_entries"):
        giver = None
        ctx = getattr(game, "mission_board_context", None)
        if isinstance(ctx, dict):
            giver = ctx.get("giver_id")
        try:
            entries = list(game.get_mission_board_entries(giver) or [])
        except Exception:
            entries = []
    if not entries:
        empty = tr(game.lang, "mission.board.no_missions")
        _r(
            screen,
            body_font,
            empty,
            (230, 230, 230),
            (0, 0, 0),
            (panel.x + 18, panel.y + 58),
            thickness=2,
        )
        return
    left_w = max(260, int(panel.width * 0.36))
    left = pygame.Rect(panel.x + 14, panel.y + 52, left_w, panel.height - 66)
    right = pygame.Rect(
        left.right + 12,
        panel.y + 52,
        panel.right - (left.right + 26),
        panel.height - 66,
    )
    pygame.draw.rect(screen, (15, 24, 36), left, border_radius=8)
    pygame.draw.rect(screen, (15, 24, 36), right, border_radius=8)
    pygame.draw.rect(screen, (120, 150, 180), left, 1, border_radius=8)
    pygame.draw.rect(screen, (120, 150, 180), right, 1, border_radius=8)
    selected = int(getattr(game, "mission_board_selected", 0) or 0) % len(entries)
    list_font = _q(14)
    row_h = list_font.get_height() + 10
    max_rows = max(4, (left.height - 18) // row_h)
    board_scroll = int(getattr(game, "mission_board_scroll", 0) or 0)
    start, end = _ui_visible_range(len(entries), selected, max_rows)
    start = max(0, min(start + board_scroll, max(0, len(entries) - max_rows)))
    end = min(len(entries), start + max_rows)
    yy = left.y + 10
    for i in range(start, end):
        row = entries[i]
        rect = pygame.Rect(left.x + 8, yy, left.width - 16, row_h - 2)
        _s(screen, rect, selected=i == selected)
        name = str(row.get("name") or row.get("title") or row.get("id") or "")
        status = str(row.get("status") or "")
        label = f"{name}  [{status}]".strip()
        color = (255, 247, 170) if i == selected else (230, 230, 230)
        _r(
            screen,
            list_font,
            _t(list_font, label, rect.width - 14),
            color,
            (0, 0, 0),
            (rect.x + 8, rect.y + 5),
            thickness=2,
        )
        yy += row_h
    _ae(screen, left, list_font, top_more=start > 0, bottom_more=end < len(entries))
    entry = entries[selected]
    detail_font = _q(15)
    detail_small = _q(13)
    dy = right.y + 10
    mission_name = str(entry.get("name") or entry.get("title") or entry.get("id") or "")
    giver = str(
        entry.get("giver_name") or entry.get("provider") or entry.get("giver_id") or ""
    )
    if mission_name:
        _r(
            screen,
            title_font,
            _t(title_font, mission_name, right.width - 20),
            (250, 250, 250),
            (0, 0, 0),
            (right.x + 10, dy),
            thickness=2,
        )
        dy += title_font.get_height() + 8
    if giver:
        _r(
            screen,
            detail_small,
            giver,
            (205, 225, 245),
            (0, 0, 0),
            (right.x + 10, dy),
            thickness=2,
        )
        dy += detail_small.get_height() + 10
    status = str(entry.get("status") or "").strip().lower()
    if status not in (
        "briefing",
        "ready_to_return",
        "available",
        "ready",
        "active",
        "completed",
    ):
        status_reason = ""
        try:
            giver_id = (
                getattr(game, "mission_board_giver", None)
                or entry.get("giver_id")
                or entry.get("provider")
            )
            if hasattr(game_missions, "mission_acceptance_reason"):
                reason_key = str(
                    game_missions.mission_acceptance_reason(
                        game, entry.get("id"), giver_id=giver_id
                    )
                    or ""
                )
                if reason_key:
                    status_reason = tr(game.lang, reason_key)
                    if not status_reason or status_reason == reason_key:
                        status_reason = reason_key
        except Exception:
            status_reason = ""
        if not status_reason:
            status_reason = tr(game.lang, "msg.option_unavailable")
        _r(
            screen,
            detail_small,
            _t(detail_small, status_reason, right.width - 20),
            (245, 205, 170),
            (0, 0, 0),
            (right.x + 10, dy),
            thickness=2,
        )
        dy += detail_small.get_height() + 8
    detail_blocks = []
    for key in (
        "description_lines",
        "accept_lines",
        "objective_lines",
        "reward_lines",
        "return_lines",
    ):
        value = entry.get(key)
        if isinstance(value, list) and value:
            detail_blocks.append((key, value))
    if not detail_blocks:
        desc = entry.get("description", "")
        if desc:
            detail_blocks.append(
                ("description", _ab(detail_font, str(desc), right.width - 24))
            )
    block_titles = {
        "description_lines": tr(game.lang, "mission.board.briefing"),
        "accept_lines": tr(game.lang, "mission.board.available"),
        "objective_lines": tr(game.lang, "mission.board.list"),
        "reward_lines": tr(game.lang, "mission.board.rewards"),
        "return_lines": tr(game.lang, "mission.board.completion"),
        "description": tr(game.lang, "mission.board.briefing"),
    }
    detail_height = right.height - (dy - right.y) - 12
    line_h = detail_font.get_height() + 4
    detail_lines = []
    for key, value in detail_blocks:
        detail_lines.append(block_titles.get(key, key.replace("_", " ").title()) + ":")
        for line in value:
            if isinstance(line, str):
                detail_lines.extend(_ab(detail_font, line, right.width - 24))
            else:
                detail_lines.extend(_ab(detail_font, str(line), right.width - 24))
        detail_lines.append("")
    if detail_lines and detail_lines[-1] == "":
        detail_lines.pop()
    detail_scroll = int(getattr(game, "mission_detail_scroll", 0) or 0)
    max_detail_lines = max(4, detail_height // line_h)
    dstart, dend = _ui_visible_range(len(detail_lines), detail_scroll, max_detail_lines)
    dstart = min(max(0, dstart), max(0, len(detail_lines) - max_detail_lines))
    dend = min(len(detail_lines), dstart + max_detail_lines)
    yy = dy
    for line in detail_lines[dstart:dend]:
        if not line:
            yy += detail_font.get_height() // 2
            continue
        color = (235, 235, 235)
        if line.endswith(":"):
            color = (200, 220, 245)
        _r(screen, detail_font, line, color, (0, 0, 0), (right.x + 10, yy), thickness=2)
        yy += line_h
    _ae(
        screen,
        right,
        detail_font,
        top_more=dstart > 0,
        bottom_more=dend < len(detail_lines),
    )
    hint = tr(game.lang, "mission.board.hint")
    _r(
        screen,
        small_font,
        hint,
        (180, 205, 225),
        (0, 0, 0),
        (panel.x + 18, panel.bottom - 28),
        thickness=2,
    )


def _story_status_tag(status):
    if status == "completed":
        return "DONE"
    if status == "active":
        return "NOW"
    if status == "available":
        return "OPEN"
    if status == "locked":
        return "LOCK"
    return str(status or "----").upper()[:4]


def _story_status_color(status):
    return {
        "locked": (135, 140, 145),
        "available": (245, 220, 135),
        "active": (120, 210, 245),
        "completed": (130, 225, 165),
    }.get(status, (220, 220, 220))


def _story_graph_label(node):
    data = node.get("data", {}) or {}
    kind = node.get("kind")
    if kind == "stage":
        return f"Stage {data.get('number', '')}".strip()
    if kind == "transition":
        return "Great Chase"
    if kind == "line":
        marker = "[-]" if node.get("expanded") else "[+]"
        return f"{marker} {data.get('number') or data.get('title') or node.get('id')}"
    return str(data.get("number") or data.get("title") or node.get("id") or "")


def _story_graph_detail_lines(game, node):
    data = node.get("data", {}) or {}
    kind = node.get("kind")
    lines = []

    def section(title, values):
        values = values if isinstance(values, list) else [values]
        clean = [str(value) for value in values if str(value or "").strip()]
        if not clean:
            return
        if lines:
            lines.append("")
        lines.append(f"# {title}")
        lines.extend(clean)

    if kind == "stage":
        section(tr(game.lang, "story.detail.stage"), [data.get("title")])
        section(tr(game.lang, "story.detail.status"), [_story_status_tag(node.get("status"))])
        line_names = [
            f"{line.get('number', '')}  {line.get('title', '')}".strip()
            for line in data.get("lines", []) or []
        ]
        section(tr(game.lang, "story.detail.lines"), line_names)
        return lines
    if kind == "line":
        role_key = "story.detail.main" if data.get("role") == "major" else "story.detail.branch"
        section(tr(game.lang, role_key), [data.get("title")])
        section(tr(game.lang, "story.detail.status"), [_story_status_tag(node.get("status"))])
        mission_names = [
            f"{mission.get('number', '')}  {mission.get('title', '')}".strip()
            for mission in data.get("missions", []) or []
        ]
        section(tr(game.lang, "story.detail.missions"), mission_names)
        return lines

    section(
        tr(game.lang, "story.detail.mission"),
        [f"{data.get('number', '')}  {data.get('title', '')}".strip()],
    )
    section(tr(game.lang, "story.detail.status"), [_story_status_tag(node.get("status"))])
    for scene in data.get("scenes", []) or []:
        if not isinstance(scene, dict):
            continue
        scene_type = scene.get("type")
        if scene_type == "dialogue":
            source = str(scene.get("source_field", "") or "")
            if source == "accept_lines":
                heading = tr(game.lang, "story.detail.intro")
            elif source == "return_lines":
                heading = tr(game.lang, "story.detail.outro")
            else:
                heading = tr(game.lang, "story.detail.dialogue")
            section(heading, scene.get("lines", []) or [])
            continue
        if scene_type != "mission":
            continue
        runtime_id = str(scene.get("runtime_id") or scene.get("mission_id") or "")
        runtime = (
            (getattr(game, "mission_book", {}) or {})
            .get("missions_by_id", {})
            .get(runtime_id, {})
        )
        if not isinstance(runtime, dict):
            section(tr(game.lang, "story.detail.runtime_missing"), [runtime_id])
            continue
        description = runtime.get("description_lines") or runtime.get("description") or runtime.get("briefing") or []
        section(tr(game.lang, "mission.board.briefing"), description)
        objectives = []
        for objective in runtime.get("objectives", []) or []:
            if isinstance(objective, dict):
                text = objective.get("text") or objective.get("description")
                if not text:
                    text = str(objective.get("type") or "objective")
                objectives.append(text)
            else:
                objectives.append(objective)
        if not objectives:
            objectives = runtime.get("objective_lines", []) or []
        section(tr(game.lang, "mission.board.list"), objectives)
        rewards = []
        for reward in runtime.get("rewards", []) or []:
            if isinstance(reward, dict):
                text = reward.get("text")
                if not text:
                    text = f"{reward.get('type', 'reward')} {reward.get('amount', '')}".strip()
                rewards.append(text)
            else:
                rewards.append(reward)
        if not rewards:
            rewards = runtime.get("reward_lines", []) or []
        section(tr(game.lang, "mission.board.rewards"), rewards)
    return lines


def _draw_story_graph_detail(screen, panel, game, node):
    title_font = _q(21, bold=True)
    body_font = _q(15)
    small_font = _q(12)
    _r(
        screen,
        title_font,
        _t(title_font, _story_graph_label(node), panel.width - 40),
        (245, 248, 250),
        (0, 0, 0),
        (panel.x + 20, panel.y + 16),
        thickness=2,
    )
    status = str(node.get("status", "locked"))
    status_text = _story_status_tag(status)
    status_surf = small_font.render(status_text, True, _story_status_color(status))
    screen.blit(status_surf, (panel.right - status_surf.get_width() - 20, panel.y + 20))
    body_rect = pygame.Rect(panel.x + 16, panel.y + 52, panel.width - 32, panel.height - 92)
    pygame.draw.rect(screen, (6, 20, 34), body_rect, border_radius=5)
    pygame.draw.rect(screen, (105, 140, 162), body_rect, 1, border_radius=5)
    wrapped = []
    for line in _story_graph_detail_lines(game, node):
        if not line:
            wrapped.append("")
        elif line.startswith("# "):
            wrapped.append(line)
        else:
            wrapped.extend(_ab(body_font, line, body_rect.width - 24))
    line_h = body_font.get_height() + 5
    max_rows = max(1, (body_rect.height - 18) // line_h)
    max_scroll = max(0, len(wrapped) - max_rows)
    scroll = max(0, min(max_scroll, int(getattr(game, "story_graph_detail_scroll", 0))))
    game.story_graph_detail_scroll = scroll
    y = body_rect.y + 10
    for line in wrapped[scroll : scroll + max_rows]:
        if not line:
            y += line_h // 2
            continue
        heading = line.startswith("# ")
        text = line[2:] if heading else line
        color = (190, 222, 240) if heading else (232, 237, 241)
        _r(screen, body_font, text, color, (0, 0, 0), (body_rect.x + 12, y), thickness=1)
        y += line_h
    if scroll > 0:
        _r(screen, small_font, "▲", (180, 205, 220), (0, 0, 0), (body_rect.right - 20, body_rect.y + 4))
    if scroll < max_scroll:
        _r(screen, small_font, "▼", (180, 205, 220), (0, 0, 0), (body_rect.right - 20, body_rect.bottom - 20))
    hint = tr(game.lang, "story.detail.controls")
    hint_surf = small_font.render(hint, True, (170, 195, 210))
    screen.blit(hint_surf, (panel.centerx - hint_surf.get_width() // 2, panel.bottom - 27))


def _draw_story_timeline_detail(screen, panel, game, font):
    graph = game.get_story_graph() if hasattr(game, "get_story_graph") else {}
    nodes = graph.get("nodes", [])
    nodes_by_id = graph.get("nodes_by_id", {})
    if not nodes:
        _r(screen, font, tr(game.lang, "preview.story_empty"), (230, 210, 170), (0, 0, 0), (panel.x + 24, panel.y + 54))
        return
    selected_id = str(getattr(game, "story_graph_selected_id", "") or "")
    if selected_id not in nodes_by_id:
        selected_id = "stage_1" if "stage_1" in nodes_by_id else nodes[0]["id"]
        game.story_graph_selected_id = selected_id
        game.story_graph_pan_initialized = False
    selected_node = nodes_by_id[selected_id]
    if getattr(game, "story_graph_view", "graph") == "detail":
        _draw_story_graph_detail(screen, panel, game, selected_node)
        return

    title_font = _q(18, bold=True)
    node_font = _q(13, bold=True)
    small_font = _q(11)
    _r(screen, title_font, tr(game.lang, "preview.story").upper(), (245, 245, 245), (0, 0, 0), (panel.x + 16, panel.y + 10), thickness=2)
    graph_rect = pygame.Rect(panel.x + 12, panel.y + 40, panel.width - 24, panel.height - 76)
    pygame.draw.rect(screen, (5, 17, 29), graph_rect)
    pygame.draw.rect(screen, (125, 165, 190), graph_rect, 1)
    top_nodes = [node for node in nodes if node.get("kind") in {"stage", "transition"}]
    top_height = 104
    top_rect = pygame.Rect(graph_rect.x, graph_rect.y, graph_rect.width, top_height)
    internal_rect = pygame.Rect(
        graph_rect.x,
        graph_rect.y + top_height,
        graph_rect.width,
        graph_rect.height - top_height,
    )
    pygame.draw.line(
        screen,
        (70, 102, 122),
        (graph_rect.x, internal_rect.y),
        (graph_rect.right, internal_rect.y),
        1,
    )
    canvas = graph.get("canvas", {}) or {}
    canvas_w = max(internal_rect.width, int(canvas.get("width", internal_rect.width)))
    canvas_h = max(internal_rect.height, int(canvas.get("height", internal_rect.height)) - 180)
    selected_pos = selected_node.get("position", [0, 0])
    if not bool(getattr(game, "story_graph_pan_initialized", False)):
        if selected_node.get("kind") in {"stage", "transition"}:
            game.story_graph_pan_x = 0.0
            game.story_graph_pan_y = 0.0
        else:
            game.story_graph_pan_x = float(selected_pos[0]) - internal_rect.width / 2
            game.story_graph_pan_y = float(selected_pos[1] - 180) - internal_rect.height / 2
        game.story_graph_pan_initialized = True
    pan_x = max(0.0, min(float(canvas_w - internal_rect.width), float(getattr(game, "story_graph_pan_x", 0.0))))
    pan_y = max(0.0, min(float(canvas_h - internal_rect.height), float(getattr(game, "story_graph_pan_y", 0.0))))
    game.story_graph_pan_x = pan_x
    game.story_graph_pan_y = pan_y

    top_centers = {}
    top_cell_w = graph_rect.width / max(1, len(top_nodes))
    for index, node in enumerate(top_nodes):
        top_centers[node["id"]] = (
            int(graph_rect.x + top_cell_w * (index + 0.5)),
            graph_rect.y + 48,
        )

    def point(node):
        if node["id"] in top_centers:
            return top_centers[node["id"]]
        position = node.get("position", [0, 0])
        return (
            int(internal_rect.x + position[0] - pan_x),
            int(internal_rect.y + position[1] - 180 - pan_y),
        )

    centers = {node["id"]: point(node) for node in nodes}
    old_clip = screen.get_clip()
    screen.set_clip(graph_rect)
    for edge in graph.get("edges", []) or []:
        source = centers.get(edge.get("from"))
        target = centers.get(edge.get("to"))
        if not source or not target:
            continue
        edge_type = edge.get("type", "major")
        color = (120, 155, 175)
        if edge_type == "stage":
            color = (205, 185, 115)
        elif edge_type == "branch":
            color = (115, 130, 145)
            points = []
            steps = max(2, int(abs(target[0] - source[0]) / 12))
            for index in range(steps + 1):
                ratio = index / steps
                x = source[0] + (target[0] - source[0]) * ratio
                y = source[1] + (target[1] - source[1]) * ratio + math.sin(ratio * math.pi * steps) * 3
                points.append((int(x), int(y)))
            pygame.draw.lines(screen, color, False, points, 2)
            continue
        pygame.draw.line(screen, color, source, target, 3)

    sizes = {
        "stage": (max(58, int(top_cell_w) - 8), 48),
        "transition": (max(66, int(top_cell_w) - 5), 48),
        "line": (106, 44),
        "mission": (102, 38),
    }
    game.story_graph_hitboxes = []
    for node in nodes:
        rect = pygame.Rect(0, 0, *sizes.get(node.get("kind"), (102, 38)))
        rect.center = centers[node["id"]]
        if not rect.colliderect(graph_rect.inflate(20, 20)):
            continue
        if rect.colliderect(graph_rect):
            game.story_graph_hitboxes.append((node["id"], rect.copy()))
        status = str(node.get("status", "locked"))
        color = _story_status_color(status)
        selected = node["id"] == selected_id
        fill = (27, 62, 82) if status != "locked" else (43, 47, 51)
        if selected:
            fill = (76, 67, 31)
        pygame.draw.rect(screen, fill, rect, border_radius=5)
        pygame.draw.rect(screen, (255, 235, 135) if selected else color, rect, 3 if selected else 2, border_radius=5)
        draw_font = _q(9, bold=True) if node.get("kind") in {"stage", "transition"} else node_font
        label = _t(draw_font, _story_graph_label(node), rect.width - 6)
        label_surf = draw_font.render(label, True, (245, 245, 245) if status != "locked" else (175, 178, 181))
        screen.blit(label_surf, (rect.centerx - label_surf.get_width() // 2, rect.y + 4))
        tag = _story_status_tag(status)
        tag_surf = small_font.render(tag, True, color)
        screen.blit(tag_surf, (rect.centerx - tag_surf.get_width() // 2, rect.bottom - 14))
    screen.set_clip(old_clip)
    hint = tr(game.lang, "story.graph.controls")
    hint_surf = small_font.render(hint, True, (170, 195, 210))
    screen.blit(hint_surf, (panel.centerx - hint_surf.get_width() // 2, panel.bottom - 26))


def _draw_story_timeline_list_legacy(screen, panel, game, font):
    small_font = _q(13)
    title_font = _q(18, bold=True)
    stages = (
        game.get_story_stage_entries()
        if hasattr(game, "get_story_stage_entries")
        else []
    )
    rows = (
        game.get_story_timeline_rows()
        if hasattr(game, "get_story_timeline_rows")
        else []
    )
    selected = (
        max(
            0,
            min(
                len(rows) - 1,
                int(getattr(game, "story_timeline_selected", 0) or 0),
            ),
        )
        if rows
        else 0
    )
    selected_id = str(rows[selected].get("id") or "") if rows else ""
    if rows:
        game.story_timeline_selected = selected
    _r(
        screen,
        title_font,
        tr(game.lang, "preview.story").upper(),
        (245, 245, 245),
        (0, 0, 0),
        (panel.x + 20, panel.y + 12),
        thickness=2,
    )
    if not stages:
        _r(
            screen,
            font,
            tr(game.lang, "preview.story_empty"),
            (230, 210, 170),
            (0, 0, 0),
            (panel.x + 24, panel.y + 54),
        )
        return
    stage_parts = []
    for stage in stages:
        stage_parts.append(
            f"[{_story_status_tag(stage.get('status', ''))} "
            f"Stage {stage.get('number', '')}: {stage.get('title', '')}]"
        )
    _r(
        screen,
        font,
        _t(font, " --- ".join(stage_parts), panel.width - 42),
        (220, 235, 245),
        (0, 0, 0),
        (panel.x + 20, panel.y + 46),
        thickness=2,
    )
    display_lines = []
    display_ids = []
    for stage in stages:
        stage_lines = stage.get("lines", []) or []
        for line_i, line in enumerate(stage_lines):
            branch = "`--" if line_i == len(stage_lines) - 1 else "|--"
            display_lines.append(
                f"{branch} [{_story_status_tag(line.get('status', ''))} "
                f"{line.get('number', '')}: {line.get('title', '')}]"
            )
            display_ids.append(str(line.get("id") or ""))
            missions = line.get("missions", []) or []
            if missions:
                display_lines.append(
                    "    `-- "
                    + " -- ".join(
                        f"[{_story_status_tag(m.get('status', ''))} {m.get('number', '')}]"
                        for m in missions
                    )
                )
                display_ids.append("|".join(str(m.get("id") or "") for m in missions))
    max_lines = max(1, (panel.height - 122) // (font.get_height() + 8))
    selected_line = 0
    if selected_id:
        for i, row_id in enumerate(display_ids):
            if selected_id in str(row_id).split("|"):
                selected_line = i
                break
    scroll = max(
        0,
        min(
            int(getattr(game, "story_timeline_scroll", 0) or 0),
            max(0, len(display_lines) - max_lines),
        ),
    )
    if selected_line < scroll:
        scroll = selected_line
    elif selected_line >= scroll + max_lines:
        scroll = selected_line - max_lines + 1
    game.story_timeline_scroll = scroll
    row_by_id = {str(row.get("id") or ""): row for row in rows}
    y = panel.y + 84
    for i, text in enumerate(display_lines[scroll : scroll + max_lines], start=scroll):
        row_id = display_ids[i] if i < len(display_ids) else ""
        is_selected = bool(row_id and selected_id in str(row_id).split("|"))
        rect = pygame.Rect(panel.x + 16, y - 3, panel.width - 32, font.get_height() + 6)
        if is_selected:
            pygame.draw.rect(screen, (54, 75, 88), rect, border_radius=4)
            pygame.draw.rect(screen, (160, 220, 245), rect, 1, border_radius=4)
        row = row_by_id.get(selected_id if is_selected else str(row_id).split("|")[0], {})
        status = (row.get("data") or {}).get("status", "")
        _r(
            screen,
            font,
            _t(font, text, panel.width - 44),
            _story_status_color(status),
            (0, 0, 0),
            (panel.x + 24, y),
            thickness=2,
        )
        y += font.get_height() + 8
    _r(
        screen,
        small_font,
        "Up/Down switch branch   Enter select   ESC back",
        (180, 205, 225),
        (0, 0, 0),
        (panel.x + 20, panel.bottom - 28),
        thickness=2,
    )


def draw_story_timeline(game, screen):
    if getattr(game, "ui_mode", None) != "story_timeline":
        return
    rows = (
        game.get_story_timeline_visible_rows()
        if hasattr(game, "get_story_timeline_visible_rows")
        else []
    )
    stages = game.get_story_stage_entries() if hasattr(game, "get_story_stage_entries") else []
    w, h = screen.get_size()
    panel = pygame.Rect(max(20, w // 12), max(20, h // 10), w - max(40, w // 6), h - max(40, h // 5))
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 150))
    screen.blit(overlay, (0, 0))
    pygame.draw.rect(screen, (18, 24, 30), panel, border_radius=6)
    pygame.draw.rect(screen, (190, 210, 220), panel, 2, border_radius=6)
    title_font = _q(24, bold=True)
    body_font = _q(16)
    small_font = _q(13)
    _r(screen, title_font, tr(game.lang, "preview.story"), (245, 245, 245), (0, 0, 0), (panel.x + 20, panel.y + 16))
    if not rows:
        _r(screen, body_font, tr(game.lang, "preview.story_empty"), (230, 210, 170), (0, 0, 0), (panel.x + 24, panel.y + 62))
        return
    selected = max(
        0,
        min(len(rows) - 1, int(getattr(game, "story_timeline_selected", 0) or 0)),
    )
    game.story_timeline_selected = selected
    tab_y = panel.y + 55
    tab_w = max(1, (panel.w - 40) // max(1, len(stages)))
    for index, stage in enumerate(stages):
        rect = pygame.Rect(panel.x + 20 + index * tab_w, tab_y, tab_w - 4, 32)
        active = index == int(getattr(game, "story_timeline_stage", 0))
        pygame.draw.rect(screen, (67, 91, 108) if active else (31, 43, 54), rect, border_radius=4)
        pygame.draw.rect(screen, (245, 220, 135) if active else (110, 135, 150), rect, 2, border_radius=4)
        label = f"{stage.get('number', index + 1)}  {stage.get('title', '')}"
        _r(screen, small_font, _t(small_font, label, rect.w - 12), (245, 245, 245), (0, 0, 0), (rect.x + 6, rect.y + 8))
    if stages:
        target = max(0, min(len(stages) - 1, int(getattr(game, "story_timeline_stage", 0))))
        previous = int(getattr(game, "story_timeline_previous_stage", target))
        progress = min(1.0, max(0.0, (time.monotonic() -
                       float(getattr(game, "story_timeline_switch_time", 0))) / 0.18))
        progress = progress * progress * (3 - 2 * progress)
        x = panel.x + 20 + round((previous + (target - previous) * progress) * tab_w)
        pygame.draw.rect(screen, (255, 226, 135), (x, tab_y + 34, tab_w - 4, 3))
    max_rows = max(1, (panel.h - 133) // 34)
    scroll = max(
        0,
        min(
            int(getattr(game, "story_timeline_scroll", 0) or 0),
            max(0, len(rows) - max_rows),
        ),
    )
    if selected < scroll:
        scroll = selected
    elif selected >= scroll + max_rows:
        scroll = selected - max_rows + 1
    game.story_timeline_scroll = scroll
    status_color = {
        "locked": (135, 140, 145),
        "available": (245, 220, 135),
        "active": (120, 210, 245),
        "completed": (130, 225, 165),
    }
    y = panel.y + 100
    for idx, row in enumerate(rows[scroll : scroll + max_rows], start=scroll):
        data = row.get("data", {})
        kind = row.get("kind")
        status = data.get("status", "")
        rect = pygame.Rect(panel.x + 20, y, panel.w - 40, 28)
        if idx == selected:
            pygame.draw.rect(screen, (54, 75, 88), rect, border_radius=4)
        if kind == "stage":
            indent = 0
            label = f"Stage {data.get('number', '')} {data.get('title', '')}"
            pygame.draw.line(
                screen,
                (120, 140, 150),
                (rect.x + 8, rect.y + 28),
                (rect.x + 8, rect.y + 34),
                2,
            )
        elif kind == "line":
            indent = 24
            label = (
                f"{data.get('number', '')} {data.get('role', 'line')} - "
                f"{data.get('title', '')}"
            )
        else:
            indent = 50
            label = f"{data.get('number', '')} {data.get('title', '')}"
        color = status_color.get(status, (220, 220, 220))
        pygame.draw.circle(screen, color, (rect.x + 10 + indent, rect.y + 14), 6)
        _r(
            screen,
            body_font,
            _t(body_font, label, rect.w - indent - 130),
            (238, 238, 238),
            (0, 0, 0),
            (rect.x + 24 + indent, rect.y + 4),
        )
        _r(
            screen,
            small_font,
            status or "-",
            color,
            (0, 0, 0),
            (rect.right - 98, rect.y + 6),
        )
        y += 34


def draw_story_title_card(game, screen):
    card = getattr(game, "story_title_card", None)
    if getattr(game, "ui_mode", None) != "story_title_card" or not isinstance(card, dict):
        return
    now = time.time()
    elapsed = now - float(card.get("started_at", now) or now)
    hold = float(card.get("hold_seconds", 1.5) or 1.5)
    fade = max(0.001, float(card.get("fade_seconds", 1.0) or 1.0))
    if elapsed <= 0.4:
        alpha = int(220 * min(1.0, elapsed / 0.4))
    elif elapsed <= hold:
        alpha = 220
    else:
        alpha = int(220 * max(0.0, 1.0 - ((elapsed - hold) / fade)))
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, max(0, min(220, alpha))))
    screen.blit(overlay, (0, 0))
    label_font = _q(30, bold=True)
    title_font = _q(22, bold=True)
    label = str(card.get("label", "Stage") or "Stage")
    title = str(card.get("title", "") or "")
    cx = screen.get_width() // 2
    cy = screen.get_height() // 2
    label_surf = label_font.render(label, True, (245, 245, 245))
    title_surf = title_font.render(title, True, (220, 235, 240))
    label_surf.set_alpha(max(0, min(255, alpha + 25)))
    title_surf.set_alpha(max(0, min(255, alpha + 25)))
    screen.blit(label_surf, (cx - label_surf.get_width() // 2, cy - 44))
    screen.blit(title_surf, (cx - title_surf.get_width() // 2, cy + 4))


def draw_story_mission_card(game, screen):
    card = getattr(game, "story_mission_card", None)
    if not isinstance(card, dict):
        return
    now = time.time()
    age = now - float(card.get("created", now) or now)
    duration = float(card.get("duration", 2.4) or 2.4)
    if age > duration:
        game.story_mission_card = None
        return
    fade = 0.35
    if age < fade:
        alpha = int(230 * (age / fade))
    elif age > duration - fade:
        alpha = int(230 * max(0.0, (duration - age) / fade))
    else:
        alpha = 230
    w, h = screen.get_size()
    card_w = min(max(360, w // 2), w - 80)
    card_h = 96
    x = w // 2 - card_w // 2
    y = h // 2 - card_h // 2 - max(30, h // 10)
    box = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
    box.fill((12, 24, 34, max(0, min(230, alpha))))
    pygame.draw.rect(box, (210, 230, 235, max(0, min(255, alpha))), box.get_rect(), 2, border_radius=6)
    screen.blit(box, (x, y))
    label_font = _q(18, bold=True)
    title_font = _q(22, bold=True)
    label = str(card.get("label", "任務進行中") or "任務進行中")
    title = str(card.get("title", "") or "")
    label_surf = label_font.render(_t(label_font, label, card_w - 40), True, (245, 230, 170))
    title_surf = title_font.render(_t(title_font, title, card_w - 40), True, (245, 248, 250))
    label_surf.set_alpha(max(0, min(255, alpha + 25)))
    title_surf.set_alpha(max(0, min(255, alpha + 25)))
    screen.blit(label_surf, (x + 22, y + 18))
    screen.blit(title_surf, (x + 22, y + 48))


def _dialog_layout(screen):
    w, h = (screen.get_width(), screen.get_height())
    ph = max(180, h // 4)
    panel = pygame.Rect(0, h - ph, w, ph)
    left = pygame.Rect(panel.x + 8, panel.y + 8, max(130, w // 4), panel.height - 16)
    portrait = pygame.Rect(
        left.x + 8, left.y + 8, left.width - 16, max(80, left.height - 48)
    )
    name = pygame.Rect(
        left.x + 8,
        portrait.bottom + 6,
        left.width - 16,
        max(24, left.bottom - portrait.bottom - 14),
    )
    right = pygame.Rect(
        left.right + 10, panel.y + 10, panel.right - left.right - 20, panel.height - 20
    )
    return {
        "panel": panel,
        "left": left,
        "portrait": portrait,
        "name": name,
        "right": right,
    }


def _resolve_dialog_node(data, node_id):
    if isinstance(data, dict):
        if isinstance(node_id, dict):
            return node_id
        if not node_id:
            return None
        if node_id in data:
            return data[node_id]
        n = data.get("nodes")
        if isinstance(n, dict):
            return n.get(node_id)
        if isinstance(n, list):
            for x in n:
                if isinstance(x, dict) and x.get("id") == node_id:
                    return x
    return None
