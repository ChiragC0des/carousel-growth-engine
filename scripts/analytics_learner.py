#!/usr/bin/env python3
"""
analytics_learner.py — Fetch analytics from Upload-Post and update learnings.json.
Runs as a post-publish step to close the feedback loop.
Can also run standalone to check all pending posts.
"""

import json
import sys
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts.utils import (
    setup_logging, load_env, save_json, OUTPUT_DIR,
    LEARNINGS_FILE, CAROUSELS_DIR, UPLOADPOST_TOKEN, UPLOADPOST_USER,
)

logger = setup_logging("analytics_learner")


def fetch_post_analytics(request_id):
    """Fetch analytics for a specific post by request_id."""
    import requests

    headers = {"Authorization": f"Bearer {UPLOADPOST_TOKEN}"}

    resp = requests.get(
        f"https://api.upload-post.com/api/uploadposts/post-analytics/{request_id}",
        headers=headers,
        timeout=30,
    )

    if resp.status_code == 404:
        return None  # Still processing

    resp.raise_for_status()
    return resp.json()


def fetch_profile_stats(platforms=None):
    """Fetch overall profile analytics per platform."""
    import requests

    if not UPLOADPOST_TOKEN or not UPLOADPOST_USER:
        return None

    platforms = platforms or ["tiktok", "instagram"]
    headers = {"Authorization": f"Bearer {UPLOADPOST_TOKEN}"}

    stats = {}
    for platform in platforms:
        resp = requests.get(
            f"https://api.upload-post.com/api/analytics/{UPLOADPOST_USER}",
            headers=headers,
            params={"platforms": platform},
            timeout=30,
        )
        if resp.ok:
            data = resp.json()
            stats[platform] = data
            logger.info(f"{platform}: {json.dumps(data)[:200]}")

        # Impressions breakdown
        resp2 = requests.get(
            f"https://api.upload-post.com/api/uploadposts/total-impressions/{UPLOADPOST_USER}",
            headers=headers,
            params={"platform": platform, "breakdown": "true"},
            timeout=30,
        )
        if resp2.ok:
            stats[f"{platform}_impressions"] = resp2.json()

    return stats


def process_pending_carousels():
    """Find all carousels with post_info.json but no analytics yet."""
    pending = []
    if not CAROUSELS_DIR.exists():
        return pending

    for carousel_dir in CAROUSELS_DIR.iterdir():
        if not carousel_dir.is_dir():
            continue
        info_file = carousel_dir / "post_info.json"
        analytics_file = carousel_dir / "analytics.json"
        if info_file.exists() and not analytics_file.exists():
            with open(info_file) as f:
                info = json.load(f)
            if info.get("request_id") and not info.get("request_id", "").startswith("dry-run"):
                pending.append({
                    "carousel_dir": str(carousel_dir),
                    "request_id": info["request_id"],
                    "published_at": info.get("published_at", ""),
                })

    return pending


def compute_learnings():
    """Recompute all learnings from post history."""
    if not LEARNINGS_FILE.exists():
        logger.warning("learnings.json not found")
        return

    with open(LEARNINGS_FILE) as f:
        learnings = json.load(f)

    history = learnings.get("post_history", [])
    if not history:
        logger.info("No post history yet")
        return

    # Hook performance
    hook_stats = {}
    for post in history:
        hs = post.get("hook_style", "unknown")
        if hs not in hook_stats:
            hook_stats[hs] = {"total_engagement": 0, "count": 0, "total_views": 0}
        hook_stats[hs]["total_engagement"] += post.get("engagement_rate", 0)
        hook_stats[hs]["count"] += 1
        hook_stats[hs]["total_views"] += post.get("views", 0)

    best_hooks = {}
    for hs, stats in hook_stats.items():
        avg = stats["total_engagement"] / max(1, stats["count"])
        best_hooks[hs] = round(avg, 2)

    # Hour performance
    hour_stats = {}
    for post in history:
        h = str(post.get("hour", -1))
        if h not in hour_stats:
            hour_stats[h] = {"total_engagement": 0, "count": 0}
        hour_stats[h]["total_engagement"] += post.get("engagement_rate", 0)
        hour_stats[h]["count"] += 1

    best_times = {}
    for h, stats in hour_stats.items():
        if stats["count"] > 0:
            avg = stats["total_engagement"] / stats["count"]
            best_times[h] = {
                "avg_engagement": round(avg, 2),
                "count": stats["count"],
            }

    # Platform comparison
    platform_stats = {"tiktok": {}, "instagram": {}}
    for post in history:
        for p in post.get("platforms", ["tiktok", "instagram"]):
            if p not in platform_stats:
                continue
            if "total_views" not in platform_stats[p]:
                platform_stats[p] = {
                    "total_views": 0, "total_likes": 0,
                    "total_comments": 0, "posts": 0,
                }
            platform_stats[p]["total_views"] += post.get("views", 0)
            platform_stats[p]["total_likes"] += post.get("likes", 0)
            platform_stats[p]["total_comments"] += post.get("comments", 0)
            platform_stats[p]["posts"] += 1

    # Engagement trend
    engagement_trend = []
    for post in history[-30:]:  # Last 30 posts
        engagement_trend.append({
            "date": post.get("published_at", "")[:10],
            "engagement_rate": post.get("engagement_rate", 0),
            "hook_style": post.get("hook_style", ""),
        })

    # Generate recommendations
    recommendations = []

    if best_hooks:
        sorted_hooks = sorted(best_hooks.items(), key=lambda x: x[1], reverse=True)
        recommendations.append(
            f"Best hook style: '{sorted_hooks[0][0]}' ({sorted_hooks[0][1]:.1f}% avg engagement)"
        )
        if len(sorted_hooks) > 1:
            recommendations.append(
                f"Worst hook style: '{sorted_hooks[-1][0]}' ({sorted_hooks[-1][1]:.1f}%)"
            )

    if best_times:
        sorted_hours = sorted(best_times.items(), key=lambda x: x[1]["avg_engagement"], reverse=True)
        top_3 = sorted_hours[:3]
        recommendations.append(
            f"Best posting hours: {', '.join(h for h, _ in top_3)}"
        )

    total_views = sum(p.get("views", 0) for p in history)
    avg_eng = sum(p.get("engagement_rate", 0) for p in history) / max(1, len(history))
    recommendations.append(
        f"Overall: {len(history)} posts, {total_views:,} total views, {avg_eng:.1f}% avg engagement"
    )

    # Detect trends
    if len(history) >= 5:
        recent = history[-5:]
        older = history[-10:-5] if len(history) >= 10 else history[:5]
        recent_avg = sum(p.get("engagement_rate", 0) for p in recent) / max(1, len(recent))
        older_avg = sum(p.get("engagement_rate", 0) for p in older) / max(1, len(older))
        change = ((recent_avg - older_avg) / max(0.1, older_avg)) * 100
        if change > 10:
            recommendations.append(f"\u2191 Improving: +{change:.0f}% engagement vs previous posts")
        elif change < -10:
            recommendations.append(f"\u2193 Declining: {change:.0f}% engagement vs previous posts")
        else:
            recommendations.append(f"\u2194 Stable: engagement flat (change: {change:.0f}%)")

    learnings["best_hooks"] = best_hooks
    learnings["best_times"] = best_times
    learnings["platform_comparison"] = platform_stats
    learnings["engagement_trend"] = engagement_trend
    learnings["recommendations"] = recommendations
    learnings["last_learned_at"] = datetime.utcnow().isoformat()

    with open(LEARNINGS_FILE, "w") as f:
        json.dump(learnings, f, indent=2, ensure_ascii=False)

    logger.info("Learnings recomputed:")
    for rec in recommendations:
        logger.info(f"  \u2192 {rec}")


def main():
    parser = argparse.ArgumentParser(
        description="Fetch analytics and update learnings"
    )
    parser.add_argument(
        "--carousel-dir",
        help="Specific carousel directory to fetch analytics for"
    )
    parser.add_argument(
        "--all-pending", action="store_true",
        help="Fetch analytics for all pending carousels"
    )
    parser.add_argument(
        "--profile", action="store_true",
        help="Also fetch profile-level analytics"
    )
    parser.add_argument(
        "--learn", action="store_true", default=True,
        help="Recompute learnings from history (default: True)"
    )
    parser.add_argument(
        "--summary", action="store_true",
        help="Print a summary of current learnings"
    )
    args = parser.parse_args()

    load_env()

    if args.summary:
        if LEARNINGS_FILE.exists():
            with open(LEARNINGS_FILE) as f:
                learnings = json.load(f)
            print(json.dumps(learnings.get("recommendations", []), indent=2))
            print(f"\nTotal posts: {learnings.get('total_posts', 0)}")
            print(f"Post history entries: {len(learnings.get('post_history', []))}")
        else:
            print("No learnings.json found. Run the pipeline first.")
        return

    if args.carousel_dir:
        info_path = Path(args.carousel_dir) / "post_info.json"
        if not info_path.exists():
            logger.error(f"No post_info.json in {args.carousel_dir}")
            sys.exit(1)

        with open(info_path) as f:
            info = json.load(f)
        request_id = info.get("request_id", "")

        if not request_id or request_id.startswith("dry-run"):
            logger.info("No valid request_id, skipping analytics fetch")
            return

        analytics = fetch_post_analytics(request_id)
        if analytics:
            analytics_path = Path(args.carousel_dir) / "analytics.json"
            save_json(analytics_path, analytics)
            logger.info(f"Analytics saved to {analytics_path}")

            # Update post_info with status
            info["status"] = "analytics_fetched"
            info["analytics_at"] = datetime.utcnow().isoformat()
            save_json(info_path, info)
        else:
            logger.info("Analytics not ready yet (post still processing)")

    elif args.all_pending:
        pending = process_pending_carousels()
        logger.info(f"Found {len(pending)} pending carousels")

        for item in pending:
            logger.info(f"Fetching analytics for {item['request_id']}...")
            analytics = fetch_post_analytics(item["request_id"])
            if analytics:
                analytics_path = Path(item["carousel_dir"]) / "analytics.json"
                save_json(analytics_path, analytics)
                logger.info(f"  Saved: {analytics_path}")
            else:
                logger.info(f"  Not ready yet")
            time.sleep(1)  # Rate limit

    if args.profile:
        fetch_profile_stats()

    if args.learn:
        compute_learnings()


if __name__ == "__main__":
    main()
