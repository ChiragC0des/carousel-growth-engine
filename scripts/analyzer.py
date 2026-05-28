#!/usr/bin/env python3
"""
analyzer.py — Website analyzer using Playwright.
Scrapes any URL to extract brand info, content, competitors, visual context.
Outputs analysis.json for slide generation.
"""

import json
import os
import sys
import time
import logging
import re as regex
from pathlib import Path
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts.utils import (
    setup_logging, load_env, save_json, run_id, OUTPUT_DIR
)

logger = setup_logging("analyzer")

# Known competitors for different niches
COMPETITOR_MAP = {
    "saas": ["Notion", "Airtable", "Linear", "Vercel", "Supabase", "Railway", "Render"],
    "ecommerce": ["Shopify", "WooCommerce", "BigCommerce", "Squarespace"],
    "ai": ["OpenAI", "Anthropic", "Midjourney", "Jasper", "Copy.ai", "Runway"],
    "coding": ["GitHub", "GitLab", "Replit", "CodePen", "StackBlitz"],
    "design": ["Figma", "Canva", "Sketch", "Adobe"],
    "marketing": ["Mailchimp", "ConvertKit", "Buffer", "Hootsuite"],
    "education": ["Coursera", "Udemy", "Skillshare", "Teachable"],
    "finance": ["Stripe", "Plaid", "Ramp", "Brex"],
    "health": ["Headspace", "Calm", "Noom", "MyFitnessPal"],
    "social": ["TikTok", "Instagram", "Twitter", "LinkedIn", "Discord"],
}

NICHE_HOOKS = {
    "saas": {
        "pain": ["Your team is wasting hours on manual processes"],
        "agitation": ["Every hour lost to inefficiency costs you money"],
        "cta": ["See how teams ship 3x faster"],
    },
    "ai": {
        "pain": ["You're still doing this manually in 2026?"],
        "agitation": ["While you work, competitors are automating"],
        "cta": ["Try it free — your AI assistant is waiting"],
    },
    "coding": {
        "pain": ["Boilerplate code is killing your productivity"],
        "agitation": ["You spend more time on setup than building"],
        "cta": ["Start building in seconds, not hours"],
    },
    "ecommerce": {
        "pain": ["Your store is losing customers at checkout"],
        "agitation": ["Every abandoned cart is money walking out the door"],
        "cta": ["Turn browsers into buyers today"],
    },
    "marketing": {
        "pain": ["Your content isn't reaching the right people"],
        "agitation": ["Great content means nothing without distribution"],
        "cta": ["Reach 10x more people with the same effort"],
    },
    "general": {
        "pain": ["There has to be a better way"],
        "agitation": ["You deserve a solution that actually works"],
        "cta": ["Discover the difference today"],
    },
}

BUSINESS_TYPE_KEYWORDS = {
    "saas": ["saas", "software", "platform", "tool", "api", "dashboard", "app"],
    "ai": ["ai", "artificial intelligence", "machine learning", "gpt", "llm", "automated"],
    "coding": ["code", "developer", "programming", "git", "deploy", "stack", "framework"],
    "ecommerce": ["shop", "store", "cart", "checkout", "product", "sell", "buy"],
    "design": ["design", "figma", "ui", "ux", "template", "creative"],
    "marketing": ["marketing", "growth", "seo", "content", "audience", "engagement"],
    "education": ["course", "learn", "tutorial", "teach", "education", "skill"],
    "finance": ["payment", "finance", "money", "invest", "banking", "crypto"],
    "social": ["social", "community", "followers", "engagement", "viral"],
}


def detect_business_type(text):
    """Classify business type from page text."""
    text_lower = text.lower()
    scores = {}
    for btype, keywords in BUSINESS_TYPE_KEYWORDS.items():
        scores[btype] = sum(1 for kw in keywords if kw in text_lower)
    if not scores or max(scores.values()) == 0:
        return "general"
    return max(scores, key=scores.get)


def detect_competitors(text):
    """Find mentioned competitors in page content."""
    text_lower = text.lower()
    found = []
    for niche, competitors in COMPETITOR_MAP.items():
        for comp in competitors:
            if comp.lower() in text_lower:
                found.append({"name": comp, "niche": niche })
    # Deduplicate
    seen = set()
    unique = []
    for c in found:
        if c["name"] not in seen:
            seen.add(c["name"])
            unique.append(c)
    return unique


def extract_colors_from_css(css_text):
    """Extract hex colors from CSS text."""
    hex_colors = regex.findall(r'#[0-9a-fA-F]{3,8}\b', css_text)
    return list(set(hex_colors))[:10]  # Top 10 unique


async def analyze_with_playwright(url):
    """Use Playwright to fully analyze a website."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()

        logger.info(f"Navigating to {url}")
        await page.goto(url, wait_until="networkidle", timeout=30000)

        # Extract page text
        page_text = await page.inner_text("body")
        title = await page.title()

        # Extract meta description
        meta_desc = await page.eval_on_selector(
            'meta[name="description"]', 'el => el?.content || ""'
        )

        # Extract all headings
        headings = await page.eval_on_selector_all(
            'h1,h2,h3', 'els => els.map(e => e.innerText?.trim()).filter(t => t)'
        )

        # Extract links for internal pages
        links = await page.eval_on_selector_all(
            'a[href]', 'els => els.map(e => ({text: e.innerText?.trim() || "", href: e.href}))'
        )

        # Find important internal pages
        nav_keywords = ["pricing", "features", "about", "product", "demo", "testimonial", "blog", "docs", "contact"]
        internal_pages = []
        base_domain = regex.match(r'https?://[^/]+', url).group()
        for link in links:
            href = link.get("href", "")
            text = link.get("text", "").lower()
            if any(kw in href.lower() or kw in text for kw in nav_keywords):
                if href.startswith("/") or (base_domain in href and "http" in href):
                    full_url = href if href.startswith("http") else base_domain + href.rstrip("/")
                    if full_url not in [p["url"] for p in internal_pages]:
                        internal_pages.append({"url": full_url, "text": link["text"]})

        internal_pages = internal_pages[:6]  # Limit to 6 pages

        # Extract colors from stylesheets
        colors = []
        style_content = await page.eval_on_selector_all(
            'style', 'els => els.map(e => e.textContent || "").join("\\n")'
        )
        if isinstance(style_content, list):
            style_content = "\n".join(style_content)
        colors = extract_colors_from_css(style_content)

        # Try to find logo
        logo_url = ""
        logo_el = await page.query_selector('img[src*="logo"], img[alt*="logo"], img[class*="logo"], header img')
        if logo_el:
            logo_url = await logo_el.get_attribute("src") or ""

        # Try to find favicon
        favicon = await page.eval_on_selector(
            'link[rel*="icon"]', 'el => el?.href || ""'
        )

        # Scrape key internal pages for more content
        extra_content = {}
        for i, pg in enumerate(internal_pages[:3]):  # Limit to 3 extra pages
            try:
                logger.info(f"Scraping internal page: {pg['url']}")
                await page.goto(pg["url"], wait_until="networkidle", timeout=20000)
                extra_text = await page.inner_text("body")
                extra_content[pg["url"]] = extra_text[:3000]  # First 3000 chars
                time.sleep(0.5)
            except Exception as e:
                logger.warning(f"Could not scrape {pg['url']}: {e}")

        await browser.close()

        # Combine all text for analysis
        all_text = page_text + " " + " ".join(extra_content.values())

        # Detect business type and competitors
        business_type = detect_business_type(all_text)
        competitors = detect_competitors(all_text)

        # Get niche-specific hooks
        hooks = NICHE_HOOKS.get(business_type, NICHE_HOOKS["general"])

        # Extract features (look for feature-like text)
        features = []
        feature_keywords = ["feature", "benefit", "capability", "what you get", "includes"]
        for line in page_text.split("\n"):
            line = line.strip()
            if 10 < len(line) < 200:
                if any(kw in line.lower() for kw in feature_keywords) or line.startswith(("•", "-", "✓", "→")):
                    features.append(line)
        features = features[:8]

        # Extract testimonials
        testimonials = []
        testimonial_section = regex.findall(
            r'(?:testimonial|review|customer|said|love)[^.]*["\u201c]([^"\u201d]{20,200})',
            page_text, regex.IGNORECASE
        )
        testimonials = testimonial_section[:3]

        # Extract pricing mentions
        pricing = regex.findall(r'[\$₹€]\s*\d+[\d,.]*(?:\s*/\s*\w+)?', all_text)
        pricing = list(set(pricing))[:5]

        return {
            "url": url,
            "analyzed_at": datetime.utcnow().isoformat(),
            "title": title,
            "meta_description": meta_desc[:500] if meta_desc else "",
            "headings": headings[:10],
            "business_type": business_type,
            "competitors": competitors,
            "colors": colors,
            "logo_url": logo_url,
            "favicon": favicon if isinstance(favicon, str) else "",
            "features": features,
            "testimonials": testimonials,
            "pricing": pricing,
            "hooks": hooks,
            "page_text_excerpt": page_text[:2000],
            "internal_pages_scraped": len(extra_content),
            "visual_context": {
                "primary_colors": colors[:3] if colors else ["#1a1a2e", "#16213e", "#0f3460"],
                "style": "modern" if "gradient" in page_text.lower() else "clean",
                "has_dark_mode": "dark" in page_text.lower(),
            }
        }


def analyze_from_trends(evaluated_trends):
    """
    Create analysis from Trend Jack Engine evaluated output.
    Uses trend data instead of URL scraping.
    """
    logger.info("Creating carousel input from Trend Jack Engine trends")

    if isinstance(evaluated_trends, str):
        with open(evaluated_trends) as f:
            data = json.load(f)
    else:
        data = evaluated_trends

    items = data.get("items", []) if isinstance(data, dict) else data
    top_items = [i for i in items if i.get("ad_score", 0) >= MIN_SCORE][:5]

    if not top_items:
        logger.warning("No items above minimum score threshold")
        return None

    # Detect dominant niche
    niches = [i.get("niche_fit", "general") for i in top_items]
    dominant_niche = max(set(niches), key=niches.count) if niches else "general"

    # Detect business type from niche
    business_type = "general"
    biz_lower = dominant_niche.lower()
    if any(kw in biz_lower for kw in ["ai", "chatbot", "automation"]):
        business_type = "ai"
    elif any(kw in biz_lower for kw in ["coding", "software", "dev", "tech"]):
        business_type = "coding"
    elif any(kw in biz_lower for kw in ["career", "job", "freelance"]):
        business_type = "saas"
    elif any(kw in biz_lower for kw in ["education", "learning", "course"]):
        business_type = "education"
    elif any(kw in biz_lower for kw in ["marketing", "growth", "content"]):
        business_type = "marketing"
    elif any(kw in biz_lower for kw in ["ecommerce", "shop", "store"]):
        business_type = "ecommerce"

    hooks = NICHE_HOOKS.get(business_type, NICHE_HOOKS["general"])

    analysis = {
        "source": "trend-jack-engine",
        "analyzed_at": datetime.utcnow().isoformat(),
        "business_type": business_type,
        "dominant_niche": dominant_niche,
        "top_trends": [
            {
                "title": item.get("title", item.get("keyword", "")),
                "score": item.get("ad_score", 0),
                "niche": item.get("niche_fit", ""),
                "hook_en": item.get("hook_en", ""),
                "hook_hi": item.get("hook_hi", ""),
                "viral_score": item.get("viral_score", 0),
            }
            for item in top_items
        ],
        "hooks": hooks,
        "visual_context": {
            "primary_colors": ["#1a1a2e", "#16213e", "#e94560"],
            "style": "bold",
            "has_dark_mode": True,
        },
        "features": [item.get("hook_en", item.get("title", ""))[:100] for item in top_items],
        "testimonials": [],
        "pricing": [],
        "competitors": [],
    }

    return analysis


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Website / Trend Analyzer for Carousel Engine")
    parser.add_argument("--url", help="Website URL to analyze.")
    parser.add_argument("--input", help="Trend Jack Engine evaluated JSON file.")
    parser.add_argument("--output", help="Output analysis file path.")
    args = parser.parse_args()

    rid = run_id()

    if args.url:
        import asyncio
        analysis = asyncio.run(analyze_with_playwright(args.url))
    elif args.input:
        analysis = analyze_from_trends(args.input)
        if not analysis:
            logger.error("Could not create analysis from trends input")
            sys.exit(1)
    else:
        logger.error("Provide --url or --input")
        sys.exit(1)

    # Save output
    out_path = args.output or OUTPUT_DIR / f"analysis_{rid}.json"
    save_json(out_path, analysis)
    logger.info(f"Analysis saved: {out_path}")
    print(str(out_path))
    return out_path


if __name__ == "__main__":
    main()
