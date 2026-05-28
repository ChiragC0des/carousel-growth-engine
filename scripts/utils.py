#!/usr/bin/env python3
"""
utils.py — Shared utilities for Carousel Growth Engine.
Image validation, env loading, logging, common helpers.
"""

import json
import logging
import os
import sys
from pathlib import Path
from datetime import datetime

# --- Paths ---
PROJECT_DIR = Path(__file__).parent.parent
OUTPUT_DIR = PROJECT_DIR / "output"
LOG_DIR = PROJECT_DIR / "logs"
SLIDES_DIR = OUTPUT_DIR / "slides"
CAROUSELS_DIR = OUTPUT_DIR / "carousals"
ANALYTICS_DIR = OUTPUT_DIR / "analytics"
LEARNINGS_FILE = OUTPUT_DIR / "learnings.json"

for d in [OUTPUT_DIR, LOG_DIR, SLIDES_DIR, CAROUSELS_DIR, ANALYTICS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# --- Env loading ---
def load_env():
    """Load .env file if python-dotenv is available."""
    try:
        from dotenv import load_dotenv
        env_path = PROJECT_DIR / ".env"
        if env_path.exists():
            load_dotenv(env_path)
    except ImportError:
        pass

load_env()

# --- API Keys ---
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
UPLOADPOST_TOKEN = os.environ.get("UPLOADPOST_TOKEN", "")
UPLOADPOST_USER = os.environ.get("UPLOADPOST_USER", "")
PROVIDER = os.environ.get("PROVIDER", "google").lower()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
GOOGLE_MODEL = os.environ.get("GOOGLE_MODEL", "gemini-2.0-flash")
MIN_SCORE = int(os.environ.get("MIN_SCORE", "7"))

# --- Logging ---
def setup_logging(name):
    """Configure logger with file + console handlers."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    fh = logging.FileHandler(LOG_DIR / f"{name}.log")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger

# --- Image validation ---
def validate_slide(image_path, index):
    """
    Validate a carousel slide image.
    Returns (is_valid, issues_list).
    Checks: format (JPG), dimensions (768x1376), file size, basic quality.
    """
    from PIL import Image

    issues = []
    path = Path(image_path)

    if not path.exists():
        return False, ["File does not exist"]

    # Check format
    if path.suffix.lower() not in ('.jpg', '.jpeg'):
        issues.append(f"Not JPG: {path.suffix}")

    try:
        img = Image.open(path)
        w, h = img.size

        # Check dimensions (allow small tolerance)
        if abs(w - 768) > 10 or abs(h - 1376) > 10:
            issues.append(f"Wrong dimensions: {w}x{h} (expected 768x1376)")

        # Check file size (min 50KB, max 5MB)
        size_kb = path.stat().st_size / 1024
        if size_kb < 50:
            issues.append(f"Too small: {size_kb:.0f}KB (min 50KB)")
        if size_kb > 5120:
            issues.append(f"Too large: {size_kb:.0f}KB (max 5MB)")

        # Check bottom 20% for text (basic: check if bottom region has high contrast)
        bottom_crop = img.crop((0, int(h * 0.8), w, h))
        bottom_gray = bottom_crop.convert('L')
        bottom_std = __import__('numpy').std(list(bottom_gray.getdata())) if 'numpy' in sys.modules else None
        # Without numpy, skip this check
        if bottom_std is not None and bottom_std > 60:
            issues.append("Possible text in bottom 20% (high contrast detected)")

    except Exception as e:
        issues.append(f"Image open error: {e}")

    return len(issues) == 0, issues

def validate_all_slides(slide_paths):
    """Validate all 6 slides. Returns list of (path, valid, issues)."""
    results = []
    for i, path in enumerate(slide_paths):
        valid, issues = validate_slide(path, i + 1)
        results.append((path, valid, issues))
    return results

# --- Learnings ---
def load_learnings():
    """Load learnings.json or return default structure."""
    if LEARNINGS_FILE.exists():
        with open(LEARNINGS_FILE) as f:
            return json.load(f)
    return {
        "version": 1,
        "total_posts": 0,
        "best_hooks": {},
        "best_times": {},
        "visual_styles": {},
        "engagement_trends": [],
        "platform_comparison": {"tiktok": {}, "instagram": {}},
        "recommendations": [],
        "post_history": []
    }

def save_learnings(data):
    """Save learnings.json."""
    with open(LEARNINGS_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# --- Helpers ---
def get_latest_file(pattern, directory=None):
    """Find the latest file matching a glob pattern."""
    d = Path(directory) if directory else OUTPUT_DIR
    files = sorted(d.glob(pattern), reverse=True)
    return files[0] if files else None

def run_id():
    """Generate a run ID from current timestamp."""
    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")

def load_json(path):
    """Load a JSON file."""
    with open(path) as f:
        return json.load(f)

def save_json(path, data):
    """Save data as JSON."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
