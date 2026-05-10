import csv
import json
import threading
import queue
import subprocess
import io
import glob
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Tuple

import tkinter as tk
from tkinter import ttk, messagebox
import tkinter.font as tkfont

from PIL import Image
from evdev import InputDevice, ecodes, list_devices

# Offline camera (OpenCV)
try:
    import cv2
    OPENCV_OK = True
except Exception:
    OPENCV_OK = False

# Bengali shaping via Pango
PANGO_OK = False
try:
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    import cairo
    PANGO_OK = True
except Exception:
    PANGO_OK = False


# CONFIGURATION
BASE_DIR = Path("Data")
DRAW_LINE_WIDTH = 2

CAM_PREVIEW_W = 960
CAM_PREVIEW_H = 540

UI_MARGIN = 8

TAG_INK = "ink"
TAG_GUIDE = "guide"
TAG_UI = "ui"

BN_FONT_CANDIDATES = ["Noto Sans Bengali", "Noto Serif Bengali", "SolaimanLipi", "Nikosh", "SutonnyMJ"]
EN_FONT_CANDIDATES = ["Arial", "DejaVu Sans", "Liberation Sans"]

SESSIONS = ["S1", "S2", "S3"]
CONDITIONS = ["Normal", "Fast", "Slow", "Disguised", "Fatigued"]

# ML/DL export settings
AUTO_CROP_ENABLED = True
CROP_PADDING_PX = 40      # add margin around ink bbox
INK_THRESHOLD = 245       # pixels darker than this are treated as ink
NORM_SIZE = (224, 224)    # ViT/CNN; change to (256,256) if you want

FIXED_SENTENCES_EN = [
    "Quick movement of the enemy will jeopardize six gunboats.",
    "The five boxing wizards jump quickly over a lazy dwarf.",
    "She swiftly judged the bizarre quality of my extra pen strokes.",
    "Heavy pressure and uneven slant often reveal writing habits.",
    "Pack my red box with five dozen quality liquor jugs."
]

FIXED_SENTENCES_BN = [
    "দ্রুতগতির লেখনীতে মানুষের স্বভাব ও মানসিক অবস্থা প্রকাশ পায়।",
    "বাংলা হাতের লেখায় মাত্রা ও যুক্তাক্ষরের গঠন গুরুত্বপূর্ণ।",
    "কলমের গতি ও চাপের তারতম্য লেখকের পরিচয় নির্ধারণে সহায়ক।",
    "আজ সকালে জানালার পাশে বসে আমি একটি চিঠি লিখেছি।",
    "ফরেনসিক বিশ্লেষণে বাংলা লেখার সূক্ষ্ম বৈশিষ্ট্য গুরুত্বপূর্ণ।"
]

FIXED_WORDS_EN = ["analysis", "forensic", "handwriting", "pressure", "movement"]
FIXED_WORDS_BN = ["বিশ্লেষণ", "ফরেনসিক", "হাতেরলেখা", "চাপ", "গতি"]
FIXED_SHAPES = ["Circle", "Square", "Triangle", "Star", "Spiral"]
FIXED_WAVES = ["Sine", "Zigzag", "Sawtooth", "SquareWave", "RandomWave"]

# Fixed Topics (spontaneous paragraph writing)
FIXED_TOPICS_EN = [
    "Topic: Describe your daily routine in 4–6 lines.",
    "Topic: Write about a stressful situation and how you handled it (4–6 lines).",
    "Topic: Explain how you prepare for an important exam (4–6 lines)."
]

FIXED_TOPICS_BN = [
    "বিষয়: আপনার দৈনন্দিন রুটিন সম্পর্কে ৪–৬ লাইনে লিখুন।",
    "বিষয়: জীবনের একটি চাপপূর্ণ অভিজ্ঞতা ও তা সামলানোর কথা ৪–৬ লাইনে লিখুন।",
    "বিষয়: গুরুত্বপূর্ণ পরীক্ষার প্রস্তুতি কীভাবে নেন তা ৪–৬ লাইনে লিখুন।"
]

FREEHAND_CANVASES = [f"Freehand Canvas {i}" for i in range(1, 6)]

PREFERRED_CAMERA_KEYWORDS = ["brio", "logitech"]
PREFERRED_WACOM_KEYWORDS = ["cintiq", "pen", "stylus"]


# Helpers
def now_iso() -> str:
    return datetime.now().isoformat()

def safe_mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)

def choose_first_available_font(candidates: List[str]) -> str:
    available = set(tkfont.families())
    for c in candidates:
        if c in available:
            return c
    return candidates[0] if candidates else "Arial"

def rel_to_participant(participant_dir: Path, abs_path: str) -> str:
    try:
        return str(Path(abs_path).relative_to(participant_dir))
    except Exception:
        return abs_path

def img_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def script_to_code(script_label: str) -> str:
    s = (script_label or "").strip().lower()
    if s.startswith("bangla") or s.startswith("bn"):
        return "BN"
    if s.startswith("english") or s.startswith("en"):
        return "EN"
    return "MIX"

def list_video_devices() -> List[str]:
    devs = sorted(glob.glob("/dev/video*"))
    devs = [d for d in devs if re.match(r"^/dev/video\d+$", d)]
    return devs

def pango_text_to_photoimage(root: tk.Tk, text: str, font_family: str, font_size: int = 28,
                            color_rgb=(136, 136, 136), italic=True) -> Optional[tk.PhotoImage]:
    if not PANGO_OK:
        return None

    style = "Italic" if italic else "Normal"
    desc = Pango.FontDescription(f"{font_family} {style} {font_size}")

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 10, 10)
    cr = cairo.Context(surface)
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(desc)
    layout.set_text(text, -1)

    _, logical = layout.get_extents()
    width = max(1, logical.width // Pango.SCALE + 12)
    height = max(1, logical.height // Pango.SCALE + 12)

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(surface)

    cr.set_source_rgba(1, 1, 1, 0)
    cr.paint()

    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(desc)
    layout.set_text(text, -1)

    r, g, b = [c / 255.0 for c in color_rgb]
    cr.set_source_rgba(r, g, b, 1.0)
    PangoCairo.show_layout(cr, layout)

    buf = io.BytesIO()
    surface.write_to_png(buf)
    return tk.PhotoImage(master=root, data=buf.getvalue())


# ML/DL: crop + normalize
def compute_ink_bbox(img_rgb: Image.Image, threshold: int) -> Optional[Tuple[int, int, int, int]]:
    gray = img_rgb.convert("L")
    mask = gray.point(lambda p: 255 if p < threshold else 0, mode="L")
    bbox = mask.getbbox()
    return bbox

def pad_bbox(bbox: Tuple[int, int, int, int], pad: int, w: int, h: int) -> Tuple[int, int, int, int]:
    l, t, r, b = bbox
    l = max(0, l - pad)
    t = max(0, t - pad)
    r = min(w, r + pad)
    b = min(h, b + pad)
    return (l, t, r, b)

def letterbox_to_size(img_rgb: Image.Image, size: Tuple[int, int]) -> Image.Image:
    tw, th = size
    w, h = img_rgb.size
    if w == 0 or h == 0:
        return Image.new("RGB", (tw, th), (255, 255, 255))

    scale = min(tw / w, th / h)
    nw = max(1, int(w * scale))
    nh = max(1, int(h * scale))

    try:
        resample = Image.Resampling.LANCZOS
    except Exception:
        resample = Image.LANCZOS

    resized = img_rgb.resize((nw, nh), resample=resample)
    out = Image.new("RGB", (tw, th), (255, 255, 255))
    ox = (tw - nw) // 2
    oy = (th - nh) // 2
    out.paste(resized, (ox, oy))
    return out

def create_crop_and_norm(png_path: Path, out_root: Path, base_name: str) -> Dict[str, object]:
    if not png_path.exists():
        return {"png_cropped": "", "png_norm": "", "bbox": None}

    img = Image.open(str(png_path)).convert("RGB")
    w, h = img.size
    bbox = compute_ink_bbox(img, INK_THRESHOLD)

    if bbox is None:
        return {"png_cropped": "", "png_norm": "", "bbox": None}

    bbox_p = pad_bbox(bbox, CROP_PADDING_PX, w, h)
    crop = img.crop(bbox_p)

    crop_dir = out_root / "png_cropped"
    norm_dir = out_root / "png_norm"
    safe_mkdir(crop_dir)
    safe_mkdir(norm_dir)

    crop_path = crop_dir / f"{base_name}.png"
    crop.save(str(crop_path))

    norm_img = letterbox_to_size(crop, NORM_SIZE)
    norm_path = norm_dir / f"{base_name}_{NORM_SIZE[0]}x{NORM_SIZE[1]}.png"
    norm_img.save(str(norm_path))

    return {
        "png_cropped": str(crop_path),
        "png_norm": str(norm_path),
        "bbox": {"left": bbox_p[0], "top": bbox_p[1], "right": bbox_p[2], "bottom": bbox_p[3]},
        "threshold": INK_THRESHOLD,
        "pad": CROP_PADDING_PX,
        "norm_size": {"w": NORM_SIZE[0], "h": NORM_SIZE[1]},
    }


# EXPORT: ink-only + crop+norm
def export_canvas_ink_only(canvas: tk.Canvas, task_root: Path, base_name: str) -> Dict[str, object]:
    ps_dir = task_root / "ps"
    png_dir = task_root / "png"
    pdf_dir = task_root / "pdf"
    safe_mkdir(ps_dir); safe_mkdir(png_dir); safe_mkdir(pdf_dir)

    ps_path = ps_dir / f"{base_name}.ps"
    png_path = png_dir / f"{base_name}.png"
    pdf_path = pdf_dir / f"{base_name}.pdf"

    hidden_ids = []

    def _hide_tag(tag: str):
        for item_id in canvas.find_withtag(tag):
            try:
                st = canvas.itemcget(item_id, "state")
                hidden_ids.append((item_id, st))
                canvas.itemconfigure(item_id, state="hidden")
            except Exception:
                pass

    _hide_tag(TAG_UI)
    _hide_tag(TAG_GUIDE)

    for item_id in canvas.find_withtag(TAG_INK):
        try:
            canvas.itemconfigure(item_id, state="normal")
        except Exception:
            pass

    canvas.update_idletasks()
    canvas.postscript(file=str(ps_path), colormode="color")

    for item_id, old_state in hidden_ids:
        try:
            canvas.itemconfigure(item_id, state=old_state if old_state else "normal")
        except Exception:
            pass
    canvas.update_idletasks()

    try:
        img = Image.open(str(ps_path))
        img.save(str(png_path))
        img.save(str(pdf_path))
    except Exception as e:
        print("Canvas export conversion warning:", e)

    out = {
        "ps": str(ps_path),
        "png": str(png_path) if png_path.exists() else "",
        "pdf": str(pdf_path) if pdf_path.exists() else "",
        "png_cropped": "",
        "png_norm": "",
        "crop_info": None
    }

    if AUTO_CROP_ENABLED and png_path.exists():
        crop_info = create_crop_and_norm(png_path, task_root, base_name)
        out["crop_info"] = crop_info
        out["png_cropped"] = crop_info.get("png_cropped", "")
        out["png_norm"] = crop_info.get("png_norm", "")

    return out



# WACOM detect (robust)
def detect_wacom_evdev() -> Tuple[Optional[InputDevice], str]:
    def _abs_code_set(dev: InputDevice) -> set:
        caps = dev.capabilities(verbose=False)
        abs_list = caps.get(ecodes.EV_ABS, [])
        codes = set()
        for item in abs_list:
            if isinstance(item, tuple) and len(item) >= 1:
                codes.add(item[0])
            else:
                codes.add(item)
        return codes

    def _score(dev: InputDevice) -> int:
        name_l = (dev.name or "").lower()
        s = 0
        for kw in PREFERRED_WACOM_KEYWORDS:
            if kw in name_l:
                s += 10
        try:
            abs_codes = _abs_code_set(dev)
            if ecodes.ABS_PRESSURE in abs_codes:
                s += 50
        except Exception:
            pass
        return s

    candidates: List[Tuple[int, InputDevice]] = []

    byid = sorted(glob.glob("/dev/input/by-id/*Wacom*event*")) + sorted(glob.glob("/dev/input/by-id/*wacom*event*"))
    for path in byid:
        try:
            dev = InputDevice(path)
            name_l = (dev.name or "").lower()
            if "wacom" not in name_l:
                continue
            abs_codes = _abs_code_set(dev)
            if ecodes.ABS_X in abs_codes and ecodes.ABS_Y in abs_codes:
                candidates.append((_score(dev) + 1000, dev))
        except Exception:
            continue

    if not candidates:
        for dev_path in list_devices():
            try:
                dev = InputDevice(dev_path)
                name_l = (dev.name or "").lower()
                if "wacom" not in name_l:
                    continue
                abs_codes = _abs_code_set(dev)
                if ecodes.ABS_X in abs_codes and ecodes.ABS_Y in abs_codes:
                    candidates.append((_score(dev), dev))
            except Exception:
                continue

    if not candidates:
        hint = (
            "No Wacom evdev device found.\n\n"
            "Checks:\n"
            "1) ls -l /dev/input/by-id | grep -i wacom\n"
            "2) groups | grep input\n"
            "3) ls -l /dev/input/event*\n"
        )
        return None, hint

    candidates.sort(key=lambda x: x[0], reverse=True)
    best = candidates[0][1]
    return best, f"Selected input device: {best.name} ({best.path})"


# CAMERA auto detect
def pick_best_camera_device() -> Optional[str]:
    if not OPENCV_OK:
        return None

    try:
        vout = subprocess.check_output(["v4l2-ctl", "--list-devices"]).decode(errors="ignore").lower()
        blocks = vout.split("\n\n")
        for blk in blocks:
            if not blk.strip():
                continue
            lines = [x.strip() for x in blk.splitlines() if x.strip()]
            if not lines:
                continue
            name = lines[0]
            dev_paths = [x for x in lines[1:] if x.startswith("/dev/video")]
            if not dev_paths:
                continue
            if any(kw in name for kw in PREFERRED_CAMERA_KEYWORDS):
                return dev_paths[0]
    except Exception:
        pass

    for dev in list_video_devices():
        cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
        if cap is not None and cap.isOpened():
            cap.release()
            return dev
        try:
            cap.release()
        except Exception:
            pass
    return None


@dataclass
class Task:
    mode: str
    category: str
    index: int
    script: str
    prompt: str
    label: str


# APP INTERFACE
class CollectorAppAuto:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Handwriting Collector (Clean + ML Export)")
        self.root.attributes("-fullscreen", True)

        self.bn_font = choose_first_available_font(BN_FONT_CANDIDATES)
        self.en_font = choose_first_available_font(EN_FONT_CANDIDATES)

        self.device, msg = detect_wacom_evdev()
        if self.device is None:
            messagebox.showerror("Wacom not found", msg)
            raise RuntimeError(msg)

        self.device_name = self.device.name
        self.device_path = self.device.path

        self.device.grab()

        ax = self.device.absinfo(ecodes.ABS_X)
        ay = self.device.absinfo(ecodes.ABS_Y)
        self.x_min, self.x_max = ax.min, ax.max
        self.y_min, self.y_max = ay.min, ay.max

        self.camera_dev = pick_best_camera_device() or ""
        self.cap = None
        self.cam_running = False
        self.cam_after_id = None
        self.current_frame_bgr = None
        self._cam_tk_img = None

        self.participant_id = ""
        self.participant_dir: Optional[Path] = None

        self.tasks: List[Task] = []
        self.task_ptr = 0

        self.capture_active = False
        self.csv_file = None
        self.csv_writer = None
        self.current_csv_path: Optional[Path] = None
        self.current_task_root: Optional[Path] = None
        self.current_base_name: Optional[str] = None

        self.event_queue: "queue.Queue[tuple]" = queue.Queue()
        self.last_x = None
        self.last_y = None
        self.stroke = 0
        self.has_any_pen_down = False
        self._prompt_img_ref = None

        self.container = tk.Frame(self.root, bg="white")
        self.container.pack(fill="both", expand=True)

        self.frames: Dict[str, tk.Frame] = {}
        self.frames["meta"] = self._build_meta_screen()
        self.frames["mode"] = self._build_mode_screen()
        self.frames["capture"] = self._build_capture_screen()
        self.frames["offline_cam"] = self._build_offline_screen()

        self._show("meta")

        threading.Thread(target=self._evdev_loop, daemon=True).start()
        self.root.after(5, self._process_queue)
        self.root.bind("<Escape>", lambda e: self._quit())

    def _show(self, name: str):
        for f in self.frames.values():
            f.pack_forget()
        self.frames[name].pack(fill="both", expand=True)

    def _quit(self):
        self._stop_task_capture(silent=True)
        self._stop_camera(silent=True)
        try:
            self.device.ungrab()
        except Exception:
            pass
        self.root.destroy()

    # Participant metadata + session info
    def _build_meta_screen(self) -> tk.Frame:
        f = tk.Frame(self.container, bg="white")
        tk.Label(f, text="Participant Metadata", font=(self.en_font, 28, "bold"), bg="white").pack(pady=16)

        info = tk.Frame(f, bg="white")
        info.pack(pady=6)
        tk.Label(info, text=f"Wacom: {self.device_name} ({self.device_path})",
                 font=(self.en_font, 12), bg="white", fg="#444").pack(anchor="w")
        cam_text = self.camera_dev if self.camera_dev else "Not found (offline mode will not work)"
        tk.Label(info, text=f"Camera auto: {cam_text}",
                 font=(self.en_font, 12), bg="white", fg="#444").pack(anchor="w")
        tk.Label(info, text=f"Bangla font: {self.bn_font} | Pango shaping: {'ON' if PANGO_OK else 'OFF'}",
                 font=(self.en_font, 12), bg="white", fg="#444").pack(anchor="w")
        tk.Label(info, text=f"ML Export: crop={AUTO_CROP_ENABLED}, pad={CROP_PADDING_PX}, thresh={INK_THRESHOLD}, norm={NORM_SIZE[0]}x{NORM_SIZE[1]}",
                 font=(self.en_font, 12), bg="white", fg="#444").pack(anchor="w")

        form = tk.Frame(f, bg="white")
        form.pack(pady=14)

        # Full metadata vars
        self.meta_vars = {
            "participant_id": tk.StringVar(value="P001"),
            "name": tk.StringVar(value=""),
            "age": tk.StringVar(value=""),
            "gender": tk.StringVar(value=""),
            "handedness": tk.StringVar(value="Right"),
            "session_id": tk.StringVar(value="S1"),
            "condition": tk.StringVar(value="Normal"),
        }

        def add_row(row: int, label: str, widget):
            tk.Label(form, text=label, font=(self.en_font, 14), bg="white")\
                .grid(row=row, column=0, sticky="e", padx=10, pady=6)
            widget.grid(row=row, column=1, sticky="w", padx=10, pady=6)

        add_row(0, "Participant ID *", tk.Entry(form, textvariable=self.meta_vars["participant_id"], font=(self.en_font, 14), width=28))
        add_row(1, "Name ", tk.Entry(form, textvariable=self.meta_vars["name"], font=(self.en_font, 14), width=28))
        add_row(2, "Age ", tk.Entry(form, textvariable=self.meta_vars["age"], font=(self.en_font, 14), width=28))

        gender_cb = ttk.Combobox(form, textvariable=self.meta_vars["gender"],
                                 values=["Male", "Female"], state="readonly", width=25)
        add_row(3, "Gender ", gender_cb)

        handed_cb = ttk.Combobox(form, textvariable=self.meta_vars["handedness"],
                                 values=["Right", "Left", "Both"], state="readonly", width=25)
        add_row(4, "Handedness", handed_cb)

        # Session dropdown
        session_cb = ttk.Combobox(form, textvariable=self.meta_vars["session_id"],
                                values=SESSIONS, state="readonly", width=25)
        add_row(5, "Session ID", session_cb)

        # Condition dropdown
        cond_cb = ttk.Combobox(form, textvariable=self.meta_vars["condition"],
                            values=CONDITIONS, state="readonly", width=25)
        add_row(6, "Writing Condition", cond_cb)

        btns = tk.Frame(f, bg="white")
        btns.pack(pady=14)
        ttk.Button(btns, text="Save & Continue", command=self._save_metadata).grid(row=0, column=0, padx=10)
        ttk.Button(btns, text="Exit (Esc)", command=self._quit).grid(row=0, column=1, padx=10)
        return f

    def _save_metadata(self):
        pid = self.meta_vars["participant_id"].get().strip()
        if not pid:
            messagebox.showerror("Missing", "Participant ID is required.")
            return

        self.participant_id = pid
        self.participant_dir = BASE_DIR / "Participants" / pid
        safe_mkdir(self.participant_dir)

        meta_path = self.participant_dir / "metadata.json"

        # LOAD existing metadata if present
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        else:
            # CREATE new metadata (first time)
            meta = {
                "participant_id": pid,
                "name": self.meta_vars["name"].get().strip(),
                "age": self.meta_vars["age"].get().strip(),
                "gender": self.meta_vars["gender"].get().strip(),
                "handedness": self.meta_vars["handedness"].get().strip(),

                "created_at": now_iso(),

                "ethics": {
                    "informed_consent_obtained": True,
                    "consent_type": "written",
                    "ethics_approval": "Self-consented academic research",
                    "data_anonymized": True,
                    "participant_identifier_type": "pseudonymized",
                    "consent_date": now_iso()
                },
                

                "device": self.device_name,
                "device_path": self.device_path,

                "auto": {
                    "pango_shaping": bool(PANGO_OK),
                    "bangla_font": self.bn_font,
                    "english_font": self.en_font,
                    "camera": self.camera_dev,
                },

                "ml_export": {
                    "auto_crop": AUTO_CROP_ENABLED,
                    "ink_threshold": INK_THRESHOLD,
                    "crop_padding_px": CROP_PADDING_PX,
                    "normalized_size": {"w": NORM_SIZE[0], "h": NORM_SIZE[1]},
                    "normalized_method": "letterbox_keep_aspect"
                },

                "entries": {
                    "offline": [],
                    "fixed": [],
                    "freehand": []
                }
            }

        # UPDATE mutable UI/session state
        meta["session"] = {
            "session_id": self.meta_vars["session_id"].get().strip() or "S1",
            "writing_condition": self.meta_vars["condition"].get().strip() or "Normal",
        }

        # Update participant info if edited
        meta["name"] = self.meta_vars["name"].get().strip()
        meta["age"] = self.meta_vars["age"].get().strip()
        meta["gender"] = self.meta_vars["gender"].get().strip()
        meta["handedness"] = self.meta_vars["handedness"].get().strip()

        meta["last_updated"] = now_iso()

        # SAVE (append-safe)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        self._show("mode")

    # MODE SELECTION 
    def _build_mode_screen(self) -> tk.Frame:
        f = tk.Frame(self.container, bg="white")
        tk.Label(f, text="Select Data Type", font=(self.en_font, 28, "bold"), bg="white").pack(pady=25)

        grid = tk.Frame(f, bg="white")
        grid.pack(pady=20)

        ttk.Button(grid, text="Offline (Auto Camera)", width=34, command=self._go_offline).grid(row=0, column=0, padx=15, pady=12)
        ttk.Button(grid, text="Fixed (BN+EN + Shapes/Waves)", width=34, command=lambda: self._start_mode("fixed")).grid(row=1, column=0, padx=15, pady=12)
        ttk.Button(grid, text="Free-hand (5 BN canvases + 5 EN canvases)", width=34, command=lambda: self._start_mode("freehand")).grid(row=2, column=0, padx=15, pady=12)

        nav = tk.Frame(f, bg="white")
        nav.pack(pady=25)
        ttk.Button(nav, text="Back", command=lambda: self._show("meta")).grid(row=0, column=0, padx=10)
        ttk.Button(nav, text="Exit (Esc)", command=self._quit).grid(row=0, column=1, padx=10)
        return f

    def _start_mode(self, mode: str):
        if self.participant_dir is None:
            messagebox.showerror("Error", "Participant not set.")
            return
        self._prepare_tasks(mode)
        self._open_task(0)
        self._show("capture")

    def _prepare_tasks(self, mode: str):
        self.tasks = []
        self.task_ptr = 0

        if mode == "fixed":
            for i, s in enumerate(FIXED_SENTENCES_EN):
                self.tasks.append(Task(mode="fixed", category="sentence", index=i, script="EN", prompt=s, label=f"Sentence_EN_{i+1}"))
            for i, s in enumerate(FIXED_SENTENCES_BN):
                self.tasks.append(Task(mode="fixed", category="sentence", index=i, script="BN", prompt=s, label=f"Sentence_BN_{i+1}"))

            for i, w in enumerate(FIXED_WORDS_EN):
                self.tasks.append(Task(mode="fixed", category="word", index=i, script="EN", prompt=w, label=f"Word_EN_{i+1}_{w}"))
            for i, w in enumerate(FIXED_WORDS_BN):
                self.tasks.append(Task(mode="fixed", category="word", index=i, script="BN", prompt=w, label=f"Word_BN_{i+1}_{w}"))

            for i, tp in enumerate(FIXED_TOPICS_EN):
                self.tasks.append(Task(mode="fixed", category="topic", index=i, script="EN",
                                    prompt=tp, label=f"Topic_EN_{i+1}"))
            for i, tp in enumerate(FIXED_TOPICS_BN):
                self.tasks.append(Task(mode="fixed", category="topic", index=i, script="BN",
                                    prompt=tp, label=f"Topic_BN_{i+1}"))

            for i, sh in enumerate(FIXED_SHAPES):
                self.tasks.append(Task(mode="fixed", category="shape", index=i, script="MIX", prompt=f"Draw Shape: {sh}", label=f"Shape_{i+1}_{sh}"))

            for i, wv in enumerate(FIXED_WAVES):
                self.tasks.append(Task(mode="fixed", category="wave", index=i, script="MIX", prompt=f"Draw Wave: {wv}", label=f"Wave_{i+1}_{wv}"))

        elif mode == "freehand":
            for i, name in enumerate(FREEHAND_CANVASES):
                self.tasks.append(Task(mode="freehand", category="freehand", index=i, script="BN",
                                       prompt=f"{name}: Write Bangla freely.", label=f"Freehand_{i+1}_BN"))
                self.tasks.append(Task(mode="freehand", category="freehand", index=i, script="EN",
                                       prompt=f"{name}: Write English freely.", label=f"Freehand_{i+1}_EN"))

    # CAPTURE UI
    def _build_capture_screen(self) -> tk.Frame:
        f = tk.Frame(self.container, bg="white")

        self.canvas = tk.Canvas(f, bg="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        panel = tk.Frame(self.canvas, bg="#f0f0f0", bd=1, relief="solid")
        self.ui_window_id = self.canvas.create_window(1, 1, anchor="ne", window=panel, tags=(TAG_UI,))

        self.sample_id_var = tk.StringVar(value="001")
        ttk.Label(panel, text="Sample ID").grid(row=0, column=0, padx=8, pady=6, sticky="e")
        ttk.Entry(panel, textvariable=self.sample_id_var, width=10).grid(row=0, column=1, padx=8, pady=6, sticky="w")

        ttk.Button(panel, text="Clear Canvas", command=self._reset_canvas).grid(row=1, column=0, columnspan=2, padx=10, pady=8, sticky="ew")
        ttk.Button(panel, text="Prev (auto save)", command=self._prev_task).grid(row=2, column=0, padx=10, pady=8)
        ttk.Button(panel, text="Next (auto save)", command=self._next_task).grid(row=2, column=1, padx=10, pady=8)
        ttk.Button(panel, text="Back to Mode", command=self._back_to_mode).grid(row=3, column=0, columnspan=2, padx=10, pady=8, sticky="ew")
        ttk.Button(panel, text="Exit (Esc)", command=self._quit).grid(row=4, column=0, columnspan=2, padx=10, pady=8, sticky="ew")

        self.header_id = self.canvas.create_text(10, 10, anchor="nw", text="", font=(self.en_font, 14, "bold"), fill="#222", tags=(TAG_UI,))
        self.status_id = self.canvas.create_text(10, 10, anchor="sw", text="Ready.", font=(self.en_font, 11), fill="#444", tags=(TAG_UI,))

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        return f

    def _on_canvas_resize(self, event):
        self.canvas.coords(self.ui_window_id, event.width - UI_MARGIN, UI_MARGIN)
        self.canvas.coords(self.status_id, 10, event.height - 8)

    def _set_status(self, text: str):
        try:
            self.canvas.itemconfigure(self.status_id, text=text)
        except Exception:
            pass

    def _back_to_mode(self):
        self._stop_task_capture(silent=True)
        self._show("mode")

    def _open_task(self, idx: int):
        if idx < 0 or idx >= len(self.tasks):
            return
        self._stop_task_capture(silent=True)

        self.task_ptr = idx
        t = self.tasks[self.task_ptr]
        sess = self.meta_vars["session_id"].get().strip() or "S1"
        cond = self.meta_vars["condition"].get().strip() or "Normal"
        instruction = ""
        if cond == "Disguised":
            instruction = " | Disguised writting"

        self.canvas.itemconfigure(
            self.header_id,
            text=(
                f"{t.mode.upper()} • {t.label} • {sess} • {cond}"
                f"{instruction} ({self.task_ptr+1}/{len(self.tasks)})"
            )
        )

        self._reset_canvas()
        self._start_task_capture()

    def _reset_canvas(self):
        self.canvas.delete(TAG_GUIDE)
        self.canvas.delete(TAG_INK)

        self.last_x = None
        self.last_y = None
        self.stroke = 0
        self.has_any_pen_down = False
        self._prompt_img_ref = None
        self._draw_guides_for_task()

    def _draw_guides_for_task(self):
        if not self.tasks:
            return

        t = self.tasks[self.task_ptr]

        cw = self.canvas.winfo_width() or self.root.winfo_screenwidth()
        ch = self.canvas.winfo_height() or self.root.winfo_screenheight()

        y_cursor = 60  # dynamic vertical cursor

        # Main prompt (task text)
        if t.script == "BN" and PANGO_OK:
            img = pango_text_to_photoimage(
                self.root,
                f"[BN] {t.prompt}",
                self.bn_font,
                font_size=26,
                color_rgb=(136, 136, 136),
                italic=True
            )
            self._prompt_img_ref = img
            if img:
                self.canvas.create_image(10, y_cursor, anchor="nw", image=img, tags=(TAG_GUIDE,))
                y_cursor += img.height() + 8   # dynamic spacing
            else:
                self.canvas.create_text(
                    10, y_cursor,
                    anchor="nw",
                    text=f"[BN] {t.prompt}",
                    font=(self.bn_font, 22, "italic"),
                    fill="#888888",
                    tags=(TAG_GUIDE,)
                )
                y_cursor += 42
        else:
            ff = self.en_font if t.script != "BN" else self.bn_font
            self.canvas.create_text(
                10, y_cursor,
                anchor="nw",
                text=f"[{t.script}] {t.prompt}",
                font=(ff, 22, "italic"),
                fill="#888888",
                tags=(TAG_GUIDE,)
            )
            y_cursor += 42

        # Disguised writing instruction (below prompt)
        cond = self.meta_vars["condition"].get().strip()
        if cond == "Disguised":
            if t.script == "BN" and PANGO_OK:
                inst = "নির্দেশনা: হাতের লেখা ইচ্ছাকৃতভাবে ভিন্নভাবে লিখুন"
                inst_img = pango_text_to_photoimage(
                    self.root,
                    inst,
                    self.bn_font,
                    font_size=22,
                    color_rgb=(180, 60, 60),
                    italic=False
                )
                if inst_img:
                    self._disguise_inst_img_ref = inst_img
                    self.canvas.create_image(10, y_cursor, anchor="nw", image=inst_img, tags=(TAG_GUIDE,))
                    y_cursor += inst_img.height() + 10
            else:
                self.canvas.create_text(
                    10, y_cursor,
                    anchor="nw",
                    text="Instruction: Intentionally change your handwriting style",
                    font=(self.en_font, 16, "italic"),
                    fill="#b44444",
                    tags=(TAG_GUIDE,)
                )
                y_cursor += 30

        # Writing guide lines
        if t.category in ("sentence", "word", "freehand", "topic"):
            y = max(130, y_cursor + 10)
            for _ in range(10):
                self.canvas.create_line(10, y, cw - 360, y, fill="#d0d0d0", tags=(TAG_GUIDE,))
                y += 80

        # Shape / wave guide box
        if t.category in ("shape", "wave"):
            self.canvas.create_rectangle(
                10, 130,
                cw - 360, ch - 60,
                outline="#d0d0d0",
                tags=(TAG_GUIDE,)
            )
            self._draw_reference_guide(t, cw, ch)

    def _draw_reference_guide(self, t: Task, cw: int, ch: int):
        import math
        x0, y0 = 40, 170
        x1, y1 = cw - 400, ch - 120
        w = x1 - x0
        h = y1 - y0
        ref = "#bfbfbf"

        if t.category == "shape":
            name = t.prompt.split(":")[-1].strip().lower()
            if name == "circle":
                self.canvas.create_oval(x0 + w*0.35, y0 + h*0.2, x0 + w*0.65, y0 + h*0.5,
                                        outline=ref, width=3, tags=(TAG_GUIDE,))
            elif name == "square":
                self.canvas.create_rectangle(x0 + w*0.35, y0 + h*0.2, x0 + w*0.65, y0 + h*0.5,
                                             outline=ref, width=3, tags=(TAG_GUIDE,))
            elif name == "triangle":
                self.canvas.create_polygon(
                    x0 + w*0.5, y0 + h*0.18,
                    x0 + w*0.35, y0 + h*0.52,
                    x0 + w*0.65, y0 + h*0.52,
                    outline=ref, fill="", width=3, tags=(TAG_GUIDE,)
                )
            elif name == "star":
                pts = [
                    (0.50, 0.18),(0.56, 0.38),(0.78, 0.38),(0.60, 0.50),(0.66, 0.70),
                    (0.50, 0.58),(0.34, 0.70),(0.40, 0.50),(0.22, 0.38),(0.44, 0.38)
                ]
                poly = []
                for px, py in pts:
                    poly += [x0 + w*px, y0 + h*py]
                self.canvas.create_polygon(*poly, outline=ref, fill="", width=3, tags=(TAG_GUIDE,))
            elif name == "spiral":
                cx = x0 + w*0.5
                cy = y0 + h*0.35
                r = min(w, h) * 0.18
                steps = 140
                pts = []
                for i in range(steps):
                    a = i * 0.25
                    rr = r * (i / steps)
                    px = cx + rr * math.cos(a)
                    py = cy + rr * math.sin(a)
                    pts += [px, py]
                self.canvas.create_line(*pts, fill=ref, width=3, tags=(TAG_GUIDE,))

        elif t.category == "wave":
            name = t.prompt.split(":")[-1].strip().lower()
            left = x0 + w*0.1
            right = x0 + w*0.9
            mid = y0 + h*0.35
            amp = h*0.12
            n = 220
            pts = []
            for i in range(n):
                x = left + (right - left) * (i / (n-1))
                if name == "sine":
                    y = mid + amp * math.sin(2 * math.pi * 3 * (i/(n-1)))
                elif name == "zigzag":
                    t01 = (i/(n-1)) * 3
                    frac = t01 - int(t01)
                    tri = 4*frac - 1 if frac < 0.5 else -4*frac + 3
                    y = mid + amp * tri
                elif name == "sawtooth":
                    t01 = (i/(n-1)) * 3
                    frac = t01 - int(t01)
                    y = mid + amp * (2*frac - 1)
                elif name == "squarewave":
                    y = mid + amp * (1 if (i//20) % 2 == 0 else -1)
                else:
                    y = mid + amp * math.sin(2*math.pi*(i/(n-1))*2) + (amp*0.25)*math.sin(2*math.pi*(i/(n-1))*11)
                pts += [x, y]
            self.canvas.create_line(*pts, fill=ref, width=3, tags=(TAG_GUIDE,))

    def _task_root(self, t: Task) -> Path:
        assert self.participant_dir is not None
        if t.mode == "freehand":
            return self.participant_dir / "freehand" / t.script
        return self.participant_dir / t.mode / t.category / t.script

    def _start_task_capture(self):
        if self.participant_dir is None or not self.tasks:
            return
        t = self.tasks[self.task_ptr]
        sid = self.sample_id_var.get().strip() or "001"

        root_dir = self._task_root(t)
        csv_dir = root_dir / "csv"
        safe_mkdir(csv_dir)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        sess = self.meta_vars["session_id"].get().strip() or "S1"
        cond = self.meta_vars["condition"].get().strip() or "Normal"
        base_name = f"{t.label}_{sess}_{cond}_sid{sid}_{stamp}"

        self.current_task_root = root_dir
        self.current_base_name = base_name
        self.current_csv_path = csv_dir / f"{base_name}.csv"

        self.csv_file = open(self.current_csv_path, "w", newline="", encoding="utf-8")
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow([
            "timestamp",
            "raw_x", "raw_y",
            "canvas_x", "canvas_y",
            "pressure", "tilt_x", "tilt_y", "distance",
            "pen_down", "stroke",
            "mode", "category", "script", "task_label", "task_prompt", 
            "sample_id", "session_id", "writing_condition",
            "task_index"
        ])

        self.capture_active = True
        self._set_status(f"Recording (auto) → {self.current_csv_path.name}")

    def _stop_task_capture(self, silent: bool = False):
        if not self.capture_active:
            return

        self.capture_active = False
        try:
            if self.csv_file:
                self.csv_file.close()
        except Exception:
            pass
        self.csv_file = None
        self.csv_writer = None

        if silent:
            return

        if self.participant_dir is None or not self.tasks or self.current_task_root is None or self.current_base_name is None:
            return

        exported = export_canvas_ink_only(self.canvas, self.current_task_root, self.current_base_name)

        t = self.tasks[self.task_ptr]
        meta_path = self.participant_dir / "metadata.json"
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)

        entry = {
            "session_id": self.meta_vars["session_id"].get().strip() or "S1",
            "writing_condition": self.meta_vars["condition"].get().strip() or "Normal",
            "timestamp": now_iso(),
            "mode": t.mode,
            "category": t.category,
            "script": t.script,
            "task_label": t.label,
            "task_prompt": t.prompt,
            "sample_id": self.sample_id_var.get().strip() or "001",
            "csv": rel_to_participant(self.participant_dir, str(self.current_csv_path)) if self.current_csv_path else "",
            "ps": rel_to_participant(self.participant_dir, exported.get("ps", "")) if exported.get("ps") else "",
            "png": rel_to_participant(self.participant_dir, exported.get("png", "")) if exported.get("png") else "",
            "pdf": rel_to_participant(self.participant_dir, exported.get("pdf", "")) if exported.get("pdf") else "",
            "png_cropped": rel_to_participant(self.participant_dir, exported.get("png_cropped", "")) if exported.get("png_cropped") else "",
            "png_norm": rel_to_participant(self.participant_dir, exported.get("png_norm", "")) if exported.get("png_norm") else "",
            "crop_info": exported.get("crop_info", None),
            "device": self.device_name,
            "device_path": self.device_path,
            "has_pen_down": bool(self.has_any_pen_down),
        }

        meta["entries"][t.mode].append(entry)
        meta["last_updated"] = now_iso()

        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        self._set_status("Saved (ink-only + cropped + normalized). Ready for next task.")

    def _prev_task(self):
        if not self.tasks:
            return
        if self.task_ptr == 0:
            messagebox.showinfo("Info", "This is the first task.")
            return
        self._stop_task_capture(silent=False)
        self._open_task(self.task_ptr - 1)

    def _next_task(self):
        if not self.tasks:
            return
        self._stop_task_capture(silent=False)
        if self.task_ptr == len(self.tasks) - 1:
            messagebox.showinfo("Done", "All tasks completed. Returning to mode selection.")
            self._show("mode")
            return
        self._open_task(self.task_ptr + 1)

    def _map_to_canvas(self, x, y) -> Tuple[float, float]:
        fx = (x - self.x_min) / (self.x_max - self.x_min) if self.x_max != self.x_min else 0.5
        fy = (y - self.y_min) / (self.y_max - self.y_min) if self.y_max != self.y_min else 0.5
        cw = self.canvas.winfo_width() or self.root.winfo_screenwidth()
        ch = self.canvas.winfo_height() or self.root.winfo_screenheight()
        return fx * cw, fy * ch

    def _evdev_loop(self):
        x = y = p = tx = ty = d = 0
        pen_down = False
        last_down = False

        for event in self.device.read_loop():
            if event.type == ecodes.EV_ABS:
                if event.code == ecodes.ABS_X: x = event.value
                elif event.code == ecodes.ABS_Y: y = event.value
                elif event.code == ecodes.ABS_PRESSURE: p = event.value
                elif event.code == ecodes.ABS_TILT_X: tx = event.value
                elif event.code == ecodes.ABS_TILT_Y: ty = event.value
                elif event.code == ecodes.ABS_DISTANCE: d = event.value
            elif event.type == ecodes.EV_KEY and event.code == ecodes.BTN_TOUCH:
                pen_down = bool(event.value)
            elif event.type == ecodes.EV_SYN:
                if pen_down and not last_down:
                    self.stroke += 1
                    self.has_any_pen_down = True

                cx, cy = self._map_to_canvas(x, y)

                if self.capture_active and self.csv_writer and self.tasks:
                    t = self.tasks[self.task_ptr]
                    sid = self.sample_id_var.get().strip() or "001"
                    sess = self.meta_vars["session_id"].get().strip() or "S1"
                    cond = self.meta_vars["condition"].get().strip() or "Normal"

                    self.csv_writer.writerow([
                        event.timestamp(),
                        x, y,
                        f"{cx:.2f}", f"{cy:.2f}",
                        p, tx, ty, d,
                        int(pen_down), self.stroke,
                        t.mode, t.category, t.script, t.label, t.prompt,
                        sid,
                        sess, cond,
                        self.task_ptr
                    ])

                self.event_queue.put((cx, cy, pen_down))
                last_down = pen_down

    def _process_queue(self):
        try:
            while True:
                cx, cy, down = self.event_queue.get_nowait()
                if down:
                    if self.last_x is not None:
                        self.canvas.create_line(self.last_x, self.last_y, cx, cy,
                                                width=DRAW_LINE_WIDTH, tags=(TAG_INK,))
                    self.last_x, self.last_y = cx, cy
                else:
                    self.last_x = None
                    self.last_y = None
        except queue.Empty:
            pass
        self.root.after(5, self._process_queue)

    # OFFLINE MODE
    def _build_offline_screen(self) -> tk.Frame:
        f = tk.Frame(self.container, bg="white")
        tk.Label(f, text="Offline Data (Auto Camera)", font=(self.en_font, 26, "bold"), bg="white").pack(pady=18)
        self.offline_info_var = tk.StringVar(value="")
        tk.Label(f, textvariable=self.offline_info_var, font=(self.en_font, 12),
                 bg="white", fg="#444").pack(pady=6)

        ctrl = tk.Frame(f, bg="white")
        ctrl.pack(pady=6)

        self.off_label_var = tk.StringVar(value="offline_page_001")
        self.off_script_var = tk.StringVar(value="Bangla")
        self.off_notes_var = tk.StringVar(value="")

        tk.Label(ctrl, text="Label", bg="white", font=(self.en_font, 12)).grid(row=0, column=0, padx=8, pady=6, sticky="e")
        tk.Entry(ctrl, textvariable=self.off_label_var, font=(self.en_font, 12), width=24).grid(row=0, column=1, padx=8, pady=6, sticky="w")

        tk.Label(ctrl, text="Script", bg="white", font=(self.en_font, 12)).grid(row=0, column=2, padx=8, pady=6, sticky="e")
        ttk.Combobox(ctrl, textvariable=self.off_script_var, values=["Bangla", "English", "Mixed"],
                    state="readonly", width=16).grid(row=0, column=3, padx=8, pady=6, sticky="w")

        tk.Label(ctrl, text="Notes (optional)", bg="white", font=(self.en_font, 12)).grid(row=1, column=0, padx=8, pady=6, sticky="e")
        tk.Entry(ctrl, textvariable=self.off_notes_var, font=(self.en_font, 12), width=54).grid(row=1, column=1, columnspan=3, padx=8, pady=6, sticky="w")

        self.cam_canvas = tk.Canvas(f, width=CAM_PREVIEW_W, height=CAM_PREVIEW_H, bg="black", highlightthickness=0)
        self.cam_canvas.pack(pady=10)

        btns = tk.Frame(f, bg="white")
        btns.pack(pady=10)
        ttk.Button(btns, text="Capture", command=self._capture_offline).grid(row=0, column=0, padx=12)
        ttk.Button(btns, text="Back to Mode", command=self._back_from_offline).grid(row=0, column=1, padx=12)
        ttk.Button(btns, text="Exit (Esc)", command=self._quit).grid(row=0, column=2, padx=12)
        return f

    def _go_offline(self):
        if self.participant_dir is None:
            messagebox.showerror("Error", "Participant not set.")
            return
        if not OPENCV_OK:
            messagebox.showerror("OpenCV missing", "opencv-python is not installed.")
            return
        if not self.camera_dev:
            self.camera_dev = pick_best_camera_device() or ""
        if not self.camera_dev:
            messagebox.showerror("Camera not found", "No usable /dev/video device found.")
            return
        self.offline_info_var.set(f"Using camera: {self.camera_dev} (auto)")
        self._show("offline_cam")
        self._start_camera()

    def _back_from_offline(self):
        self._stop_camera(silent=True)
        self._show("mode")

    def _start_camera(self):
        if self.cam_running:
            return
        self.cap = cv2.VideoCapture(self.camera_dev, cv2.CAP_V4L2)
        if not self.cap.isOpened():
            messagebox.showerror("Camera error", f"Cannot open camera {self.camera_dev}")
            self.cap = None
            return
        self.cam_running = True
        self._update_camera_frame()

    def _stop_camera(self, silent: bool = False):
        self.cam_running = False
        if self.cam_after_id is not None:
            try:
                self.root.after_cancel(self.cam_after_id)
            except Exception:
                pass
            self.cam_after_id = None
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
        self.cap = None
        self.current_frame_bgr = None
        if not silent:
            self.cam_canvas.delete("all")

    def _update_camera_frame(self):
        if not self.cam_running or self.cap is None:
            return
        ok, frame = self.cap.read()
        if ok:
            self.current_frame_bgr = frame
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb).resize((CAM_PREVIEW_W, CAM_PREVIEW_H))
            self._cam_tk_img = tk.PhotoImage(master=self.root, data=img_to_png_bytes(img))
            self.cam_canvas.delete("all")
            self.cam_canvas.create_image(0, 0, anchor="nw", image=self._cam_tk_img)
        self.cam_after_id = self.root.after(30, self._update_camera_frame)

    def _capture_offline(self):
        if self.participant_dir is None:
            return
        if self.current_frame_bgr is None:
            messagebox.showwarning("No frame", "Camera not ready yet.")
            return
        label = (self.off_label_var.get().strip() or "offline").replace(" ", "_")
        script_code = script_to_code(self.off_script_var.get().strip())
        notes = self.off_notes_var.get().strip()

        out_dir = self.participant_dir / "offline" / "images" / script_code / "captured"
        safe_mkdir(out_dir)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = out_dir / f"{label}_{script_code}_{stamp}.jpg"

        cv2.imwrite(str(dst), self.current_frame_bgr)

        meta_path = self.participant_dir / "metadata.json"
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)

        meta["entries"]["offline"].append({
            "session_id": self.meta_vars["session_id"].get().strip() or "S1",
            "writing_condition": self.meta_vars["condition"].get().strip() or "Normal",
            "timestamp": now_iso(),
            "script": script_code,
            "label": label,
            "notes": notes,
            "image": rel_to_participant(self.participant_dir, str(dst)),
            "camera_device": self.camera_dev
        })
        meta["last_updated"] = now_iso()

        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        messagebox.showinfo("Captured", f"Saved:\n{dst}")
        self.off_notes_var.set("")


def main():
    safe_mkdir(BASE_DIR)
    root = tk.Tk()
    CollectorAppAuto(root)
    root.mainloop()

if __name__ == "__main__":
    main()