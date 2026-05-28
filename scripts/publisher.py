#!/usr/bin/env python3
"""
publisher.py — Multi-platform carousel publisher via Upload-Post API.
Publishes 6-slide carousels to TikTok, Instagram, Facebook, WhatsApp.
Fetches analytics and updates learnings.json.
"""

import json
import sys
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts.utils import (
    setup_logging, load_env, save_json, run_id, OUTPUT_DIR,
    CAROUSELS_DIR, LEARNINGS_FILE, UPLOADPOST_TOKEN, UPLOADPOST_USER,
)

logger = setup_logging("publisher")

UPLOADPOST_API = "https://api.upload-post.com"
PLATFORM_MAP = {
    "tiktok": "tiktok",
    "instagram": "instagram",
    "facebook": "facebook",
    "whatsapp": "whatsapp",
}


def validate_carousel_dir(carousel_dir):
    """Validate that carousel dir has all required files."""
    d = Path(carousel_dir)
    if not d.is_dir():
        raise ValueError(f"Not a directory: {carousel_dir}")

    slides = sorted(d.glob("slide_*.jpg"))
    if len(slides) != 6:
        raise ValueError(f"Expected 6 slides, found {len(slides)} in {carousel_dir}")

    metadata_file = d / "post_metadata.json"
    if not metadata_file.exists():
        logger.warning("post_metadata.json not found, using defaults")

    return slides


def publish_carousel(carousel_dir, platforms=None, dry_run=False):
    """
    Publish carousel to multiple platforms via Upload-Post API.

    Args:
        carousel_dir: Path to the carousel directory with slide_*.jpg
        platforms: List of platforms to publish to
        dry_run: If True, skip actual API call and simulate
    """
    import requests

    load_env()

    if not UPLOADPOST_TOKEN or not UPLOADPOST_USER:
        logger.warning(
            "UPLOADPOST_TOKEN or UPLOADPOST_USER not set. "
            "Get free credentials at https://upload-post.com"
        )
        if not dry_run:
            raise ValueError("UPLOADPOST_TOKEN and UPLOADPOST_USER required for publishing")

    slides = validate_carousel_dir(carousel_dir)
    platforms = platforms or ["tiktok", "instagram"]

    # Load metadata
    metadata_file = Path(carousel_dir) / "post_metadata.json"
    if metadata_file.exists():
        with open(metadata_file) as f:
            metadata = json.load(f)
    else:
        metadata = {
            "caption": "Check out this carousel! #trending #viral",
            "tiktok_title": "Trending now!",
            "hashtags": ["#trending", "#viral"],
            "auto_music": True,
            "privacy": "PUBLIC_TO_EVERYONE",
        }

    caption = metadata.get("caption", "Check out this carousel! #trending")
    title = metadata.get("tiktok_title", "Trending")

    if dry_run:
        logger.info("DRY RUN — not actually publishing")
        logger.info(f"  Platforms: {platforms}")
        logger.info(f"  Slides: {[str(s) for s in slides]}")
        logger.info(f"  Caption: {caption[:80]}...")
        return {
            "dry_run": True,
            "platforms": platforms,
            "slides": [str(s) for s in slides],
            "request_id": "dry-run-" + run_id(),
        }

    # Open slide files for multipart upload
    files = []
    file_handles = []
    try:
        for i, slide_path in enumerate(slides):
            fh = open(slide_path, "rb")
            file_handles.append(fh)
            files.append(
                ("photos[]", (f"slide_{i+1}.jpg", fh, "image/jpeg"))
            )

        # Build platform params
        platform_params = []
        for p in platforms:
            platform_params.append(("platform[]", p))

        data = platform_params + [
            ("caption", caption),
            ("title", title),
            ("auto_add_music", "true"),
            ("privacy_level", metadata.get("privacy", "PUBLIC_TO_EVERYONE")),
            ("async_upload", "true"),
        ]

        headers = {"Authorization": f"Bearer {UPLOADPOST_TOKEN}"}

        logger.info(f"Publishing carousel to {platforms}...")

        resp = requests.post(
            f"{UPLOADPOST_API}/api/upload_photos",
            headers=headers,
            data=dict(data),
            files=files,
            timeout=120,
        )

        if resp.status_code == 401:
            raise ValueError("Upload-Post API auth failed. Check UPLOADPOST_TOKEN.")

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 60))
            logger.warning(f"Rate limited. Retry after {retry_after}s")
            time.sleep(retry_after)
            # Retry once
            resp = requests.post(
                f"{UPLOADPOST_API}/api/upload_photos",
                headers=headers,
                data=dict(data),
                files=files,
                timeout=120,
            )

        resp.raise_for_status()
        result = resp.json()

        request_id = result.get("request_id", result.get("id", run_id()))
        logger.info(f"Published! Request ID: {request_id}")

        # Save post-info for analytics tracking
        post_info = {
            "request_id": request_id,
            "carousel_dir": str(carousel_dir),
            "platforms": platforms,
            "published_at": datetime.utcnow().isoformat(),
            "caption": caption,
            "slides": [str(s) for s in slides],
            "status": "uploaded",
        }

        info_path = Path(carousel_dir) / "post_info.json"
        save_json(info_path, post_info)

        return post_info

    finally:
        for fh in file_handles:
            fh.close()


def fetch_analytics(request_id=None, carousel_dir=None):
    """Fetch per-post analytics from Upload-Post API."""
    import requests

    load_env()

    if not UPLOADPOST_TOKEN or not UPLOADPOST_USER:
        logger.warning("UPLOADPOST_TOKEN not set, skipping analytics")
        return None

    # Find request_id from carousel_dir if not given
    if not request_id and carousel_dir:
        info_path = Path(carousel_dir) / "post_info.json"
        if info_path.exists():
            with open(info_path) as f:
                post_info = json.load(f)
                request_id = post_info.get("request_id")

    if not request_id:
        logger.warning("No request_id provided and none found in carousel dir")
        return None

    headers = {"Authorization": f"Bearer {UPLOADPOST_TOKEN}"}

    # Per-post analytics
    logger.info(f"Fetching analytics for request: {request_id}")
    resp = requests.get(
        f"{UPLOADPOST_API}/api/uploadposts/post-analytics/{request_id}",
        headers=headers,
        timeout=30,
    )

    if resp.status_code == 404:
        logger.info("Analytics not ready yet (post still processing)")
        return None

    resp.raise_for_status()
    analytics = resp.json()

    logger.info(f"Analytics: {json.dumps(analytics, indent=2)[:500]}")
    return analytics


def fetch_profile_analytics(platforms=None):
    """Fetch overall profile analytics."""
    import requests

    load_env()

    if not UPLOADPOST_TOKEN or not UPLOADPOST_USER:
        return None

    platforms = platforms or ["tiktok", "instagram"]
    headers = {"Authorization": f"Bearer {UPLOADPOST_TOKEN}"}

    all_stats = {}
    for platform in platforms:
        logger.info(f"Fetching {platform} profile analytics...")
        resp = requests.get(
            f"{UPLOADPOST_API}/api/analytics/{UPLOADPOST_USER}",
            headers=headers,
            params={"platforms": platform},
            timeout=30,
        )

        if resp.ok:
            stats = resp.json()
            all_stats[platform] = stats
            logger.info(f"  {platform}: {json.dumps(stats)[:200]}")

    return all_stats


def update_learnings(analytics, carousel_dir):
    """Update learnings.json with new analytics data."""
    from scripts.utils import load_learnings, save_learnings

    if not analytics:
        return

    learnings = load_learnings()

    # Extract metrics
    views = analytics.get("views", analytics.get("impressions", 0))
    likes = analytics.get("likes", 0)
    comments = analytics.get("comments", 0)
    shares = analytics.get("shares", 0)

    engagement = likes + comments + shares
    engagement_rate = (engagement / views * 100) if views > 0 else 0

    # Load slide prompts for correlation
    prompts_file = Path(carousel_dir) / "slide_prompts.json"
    hook_style = "unknown"
    if prompts_file.exists():
        with open(prompts_file) as f:
            prompts = json.load(f)
            hook_prompt = prompts.get(1, {}).get("prompt", "")
            if "?" in hook_prompt[:50]:
                hook_style = "question"
            elif "!" in hook_prompt[:50]:
                hook_style = "bold_claim"
            else:
                hook_style = "pain_point"

    # Track hook performance
    best_hooks = learnings.get("best_hooks", {})
    if hook_style not in best_hooks:
        best_hooks[hook_style] = 0
    best_hooks[hook_style] += engagement_rate

    # Track posting time performance
    now = datetime.utcnow()
    hour_key = str(now.hour)
    day_key = now.strftime("%A")
    best_times = learnings.get("best_times", {})
    if hour_key not in best_times:
        best_times[hour_key] = {"total_engagement": 0, "count": 0}
    best_times[hour_key]["total_engagement"] += engagement_rate
    best_times[hour_key]["count"] = best_times[hour_key].get("count", 0) + 1

    # Add to post history
    post_record = {
        "carousel_dir": str(carousel_dir),
        "published_at": now.isoformat(),
        "hook_style": hook_style,
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "engagement_rate": round(engagement_rate, 2),
        "hour": now.hour,
        "day": day_key,
    }

    history = learnings.get("post_history", [])
    history.append(post_record)

    # Keep rolling 100-post history
    if len(history) > 100:
        history = history[-100:]

    learnings["version"] = learnings.get("version", 1) + 1
    learnings["total_posts"] = len(history)
    learnings["best_hooks"] = best_hooks
    learnings["best_times"] = best_times
    learnings["post_history"] = history
    learnings["last_updated"] = now.isoformat()

    # Generate recommendations
    recommendations = []
    if best_hooks:
        top_hook = max(best_hooks, key=best_hooks.get)
        recommendations.append(
            f"Top hook style: '{top_hook}' with avg engagement "
            f"{best_hooks[top_hook]/max(1, sum(1 for h in history if h.get('hook_style')==top_hook)):.1f}%"
        )

    active_hours = {
        k: v["total_engagement"] / max(1, v["count"])
        for k, v in best_times.items()
        if v.get("count", 0) > 0
    }
    if active_hours:
        best_hour = max(active_hours, key=active_hours.get)
        recommendations.append(f"Best posting hour: {best_hour}:00 UTC")

    avg_eng = sum(h.get("engagement_rate", 0) for h in history) / max(1, len(history))
    recommendations.append(
        f"Average engagement rate: {avg_eng:.1f}% across {len(history)} posts"
    )

    learnings["recommendations"] = recommendations

    save_learnings(learnings)
    logger.info(f"Learnings updated. Total posts: {learnings['total_posts']}")
    for rec in recommendations:
        logger.info(f"  \u2192 {rec}")


def main():
    parser = argparse.ArgumentParser(
        description="Publish carousel to social media platforms"
    )
    parser.add_argument(
        "carousel_dir",
        help="Path to carousel directory with slide_*.jpg files"
    )
    parser.add_argument(
        "--platforms", nargs="+",
        default=["tiktok", "instagram", "facebook", "whatsapp"],
        choices=["tiktok", "instagram", "facebook", "whatsapp", "all"],
        help="Platforms to publish to"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Simulate publishing without API calls"
    )
    parser.add_argument(
        "--fetch-analytics", action="store_true",
        help="Fetch analytics after publishing"
    )
    parser.add_argument(
        "--learn", action="store_true",
        help="Update learnings.json with analytics"
    )
    args = parser.parse_args()

    load_env()

    platforms = args.platforms
    if "all" in platforms:
        platforms = ["tiktok", "instagram", "facebook", "whatsapp"]

    # Publish
    try:
        result = publish_carousel(args.carousel_dir, platforms, args.dry_run)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)

    # Optionally fetch analytics
    if args.fetch_analytics and not args.dry_run:
        analytics = fetch_analytics(carousel_dir=args.carousel_dir)
        if analytics and args.learn:
            update_learnings(analytics, args.carousel_dir)

    # Output result
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
