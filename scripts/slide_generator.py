#!/usr/bin/env python3
"""
slide_generator.py — Gemini-powered 6-slide carousel generator.
Takes analysis.json from analyzer.py and generates 6 visually coherent slides.
Slide 1 from text prompt; slides 2-6 use image-to-image with slide 1 as reference.
"""

import json
import sys
import time
import base64
import logging
import argparse
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts.utils import (
    setup_logging, load_env, save_json, run_id, OUTPUT_DIR,
    SLIDES_DIR, CAROUSELS_DIR, GEMINI_API_KEY, PROVIDER,
    OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL,
    GOOGLE_MODEL
)

logger = setup_logging("slide_generator")

# 6-Slide Narrative Arc templates
SLIDE_TEMPLATES = {
    1: {
        "name": "Hook",
        "purpose": "Stop the scroll",
        "prompt_structure": "Bold, eye-catching hook slide. {hook_text}. Dark background with vibrant accent colors. Large readable text centered. No text in bottom 20%. Clean modern design with {brand_colors}. Style: {visual_style}. Minimalist, high contrast text."
    },
    2: {
        "name": "Problem",
        "purpose": "Agitate the pain",
        "prompt_structure": "Problem/agitation slide. '{pain_point}' written prominently. Show the frustration visually. Consistent style with reference slide: same colors, typography, aesthetic. {brand_colors}. No text in bottom 20%."
    },
    3: {
        "name": "Agitation",
        "purpose": "Make it worse",
        "prompt_structure": "Amplification slide. '{agitation_text}'. What are they missing? Show FOMO/consequence. Same visual style as reference slide — matching colors {brand_colors}, same aesthetic. Dramatic but clean design. No text in bottom 20%."
    },
    4: {
        "name": "Solution",
        "purpose": "Introduce the answer",
        "prompt_structure": "Solution reveal slide. '{solution_text}'. Introduce the product/service positively. Bright, hopeful tone. Same visual DNA as reference slide — colors {brand_colors}. Show product/benefit clearly. No text in bottom 20%."
    },
    5: {
        "name": "Feature",
        "purpose": "Show in action",
        "prompt_structure": "Feature showcase slide. '{feature_text}'. Clean visual showing the key value proposition. Same style as reference — {brand_colors}, {visual_style}. Professional, modern. No text in bottom 20%."
    },
    6: {
        "name": "CTA",
        "purpose": "Call to action",
        "prompt_structure": "Call-to-action slide. '{cta_text}'. Bold, urgent, clear. Strong contrasting colors {brand_colors}. Action-oriented design. Include sense of urgency. Same visual style as reference. No text in bottom 20%."
    }
}


def encode_image(path):
    """Base64 encode an image file."""
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def build_slide_prompts(analysis, learnings=None):
    """Build 6 slide prompts from analysis + learnings data."""
    hooks = analysis.get("hooks", {})
    business_type = analysis.get("business_type", "general")
    visual = analysis.get("visual_context", {})
    brand_colors = visual.get("primary_colors", ["#1a1a2e", "#e94560"])
    visual_style = visual.get("style", "modern")

    # Get best hook style from learnings
    best_hook_style = "question"
    if learnings:
        best_hooks = learnings.get("best_hooks", {})
        if best_hooks:
            best_hook_style = max(best_hooks, key=best_hooks.get)

    # Build slide content
    hook_text = hooks.get("pain", ["There has to be a better way"])[0]
    pain_point = hook_text
    agitation_text = hooks.get("agitation", ["Every day you wait costs you more"])[0]
    solution_text = "Here's the solution you've been waiting for"
    if analysis.get("headings"):
        solution_text = analysis["headings"][0]

    # Build feature text from analysis
    features = analysis.get("features", [])
    feature_text = features[0] if features else "Powerful features that just work"

    cta_text = hooks.get("cta", ["Swipe to learn more \u2192"])[0]

    # If from Trend Jack, use trend data
    top_trends = analysis.get("top_trends", [])
    if top_trends:
        tt = top_trends[0]
        hook_text = tt.get("hook_en", tt.get("title", hook_text))
        pain_point = tt.get("title", pain_point)
        feature_text = tt.get("niche", feature_text)

    color_str = f"primary colors {brand_colors[0]}"
    if len(brand_colors) > 1:
        color_str += f" and {brand_colors[1]}"

    prompts = {}
    for slide_num in range(1, 7):
        tmpl = SLIDE_TEMPLATES[slide_num]
        filled = tmpl["prompt_structure"].format(
            hook_text=hook_text,
            pain_point=pain_point,
            agitation_text=agitation_text,
            solution_text=solution_text,
            feature_text=feature_text,
            cta_text=cta_text,
            brand_colors=color_str,
            visual_style=visual_style,
        )
        prompts[slide_num] = {
            "name": tmpl["name"],
            "purpose": tmpl["purpose"],
            "prompt": filled,
        }

    return prompts


def generate_with_gemini(prompt, reference_image_path=None, slide_num=1):
    """Generate an image using Gemini API."""
    import google.generativeai as genai

    if not GEMINI_API_KEY:
        raise ValueError(
            "GEMINI_API_KEY is required. Get one free at https://aistudio.google.com/app/apikey"
        )

    genai.configure(api_key=GEMINI_API_KEY)

    # Use Gemini 2.0 Flash image generation
    model = genai.GenerativeModel("gemini-2.0-flash-exp-image-generation")

    generation_config = {
        "temperature": 0.9,
        "top_p": 0.95,
        "top_k": 40,
    }

    content_parts = []

    # Slides 2-6 use slide 1 as reference for visual coherence
    if reference_image_path and slide_num > 1:
        ref_b64 = encode_image(reference_image_path)
        content_parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": ref_b64
            }
        })
        content_parts.append(
            "IMPORTANT: Use the SAME visual style, colors, and aesthetic as this reference image. "
            "Keep typography and color scheme identical. Now create this slide: " + prompt
        )
    else:
        content_parts.append(prompt)

    logger.info(f"Sending prompt to Gemini for slide {slide_num}...")
    response = model.generate_content(
        content_parts,
        generation_config=generation_config,
    )

    # Extract image from response
    for candidate in response.candidates:
        for part in candidate.content.parts:
            if hasattr(part, "inline_data") and part.inline_data:
                img_data = part.inline_data.data
                if isinstance(img_data, str):
                    img_data = base64.b64decode(img_data)
                return img_data

    raise RuntimeError("No image generated in Gemini response")


def generate_with_openai(prompt, reference_image_path=None, slide_num=1):
    """Generate an image using OpenAI DALL-E API (fallback)."""
    import requests

    if not OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY is required for OpenAI provider")

    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": "dall-e-3",
        "prompt": f"Vertical carousel slide (9:16 ratio): {prompt}. Professional, modern design. No text in bottom 20%.",
        "n": 1,
        "size": "1024x1792",
        "quality": "hd",
    }

    logger.info(f"Sending prompt to OpenAI for slide {slide_num}...")
    resp = requests.post(
        f"{OPENAI_BASE_URL}/images/generations",
        headers=headers,
        json=payload,
        timeout=120,
    )
    resp.raise_for_status()

    result = resp.json()
    img_url = result["data"][0]["url"]

    # Download the image
    img_resp = requests.get(img_url, timeout=30)
    img_resp.raise_for_status()
    return img_resp.content


def resize_to_slide(img_data, target_w=768, target_h=1376):
    """Resize generated image to slide dimensions."""
    from PIL import Image
    import io

    img = Image.open(io.BytesIO(img_data))
    img = img.resize((target_w, target_h), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def generate_all_slides(analysis, carousel_dir, use_gemini=True):
    """Generate all 6 slides for a carousel."""
    from PIL import Image
    import io

    load_env()
    learnings = None
    learnings_file = OUTPUT_DIR / "learnings.json"
    if learnings_file.exists():
        with open(learnings_file) as f:
            learnings = json.load(f)

    # Build prompts
    slide_prompts = build_slide_prompts(analysis, learnings)
    save_json(carousel_dir / "slide_prompts.json", slide_prompts)

    slides = []
    slide_1_path = None

    for slide_num in range(1, 7):
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logger.info(f"Generating slide {slide_num}/6 (attempt {attempt + 1})")

                prompt = slide_prompts[slide_num]["prompt"]
                ref_path = slide_1_path if slide_num > 1 else None

                if use_gemini:
                    img_data = generate_with_gemini(prompt, ref_path, slide_num)
                else:
                    img_data = generate_with_openai(prompt, ref_path, slide_num)

                # Resize to slide dimensions
                img_bytes = resize_to_slide(img_data)

                # Save slide
                slide_path = carousel_dir / f"slide_{slide_num}.jpg"
                with open(slide_path, "wb") as f:
                    f.write(img_bytes)

                if slide_num == 1:
                    slide_1_path = str(slide_path)

                slides.append(str(slide_path))
                logger.info(f"Slide {slide_num} saved: {slide_path}")

                # Rate limit
                if slide_num < 6:
                    time.sleep(2)

                break

            except Exception as e:
                logger.error(f"Slide {slide_num} attempt {attempt + 1} failed: {e}")
                if attempt == max_retries - 1:
                    raise
                time.sleep(5)

    # Save caption
    build_caption(analysis, carousel_dir)

    return slides, slide_prompts


def build_caption(analysis, carousel_dir):
    """Build platform-optimized caption and metadata."""
    hooks = analysis.get("hooks", {})
    business_type = analysis.get("business_type", "general")
    top_trends = analysis.get("top_trends", [])

    # Build hashtags
    base_tags = ["#trending", "#viral", "#fyp", "#carousel"]
    niche_tags = {
        "ai": ["#ai", "#artificialintelligence", "#tech", "#machinelearning", "#chatgpt"],
        "saas": ["#saas", "#software", "#startup", "#productivity", "#tech"],
        "coding": ["#coding", "#developer", "#programming", "#tech", "#webdev"],
        "ecommerce": ["#ecommerce", "#onlineshopping", "#business", "#entrepreneur"],
        "marketing": ["#marketing", "#growth", "#contentcreator", "#socialmedia", "#digitalmarketing"],
        "education": ["#education", "#learning", "#edtech", "#study"],
    }

    tags = base_tags + niche_tags.get(business_type, [])
    if top_trends:
        for t in top_trends[:2]:
            title = t.get("title", t.get("keyword", ""))
            if title:
                clean = "".join(
                    c for c in title if c.isalnum() or c == " "
                ).replace(" ", "")
                if clean:
                    tags.append(f"#{clean[:20]}")

    tags = list(dict.fromkeys(tags))[:15]  # Dedup and limit

    hook = hooks.get("pain", ["Follow for more tips!"])[0]

    caption = f"{hook}\n\nSwipe to see the full breakdown \u2190\n\n{' '.join(tags)}"

    # TikTok title (max 90 chars)
    tiktok_title = f"{hook[:50]} {' '.join(tags[:5])}"
    tiktok_title = tiktok_title[:90]

    metadata = {
        "caption": caption,
        "tiktok_title": tiktok_title,
        "hashtags": tags,
        "platforms": ["tiktok", "instagram", "facebook", "whatsapp"],
        "business_type": business_type,
        "auto_music": True,
        "privacy": "PUBLIC_TO_EVERYONE",
    }

    save_json(carousel_dir / "post_metadata.json", metadata)

    with open(carousel_dir / "caption.txt", "w") as f:
        f.write(caption)

    with open(carousel_dir / "tiktok_title.txt", "w") as f:
        f.write(tiktok_title)

    logger.info(f"Caption saved: {len(caption)} chars, {len(tags)} hashtags")
    return metadata


def main():
    parser = argparse.ArgumentParser(
        description="Generate 6-slide carousel from analysis JSON"
    )
    parser.add_argument(
        "--input", required=True,
        help="Analysis JSON file from analyzer.py"
    )
    parser.add_argument(
        "--output-dir",
        help="Output directory for slides (default: output/carousals/carousel_TIMESTAMP)"
    )
    parser.add_argument(
        "--provider", choices=["google", "openai"],
        help="Override AI provider (default: from .env)"
    )
    args = parser.parse_args()

    load_env()

    rid = run_id()
    carousel_dir = Path(args.output_dir) if args.output_dir else CAROUSELS_DIR / f"carousel_{rid}"
    carousel_dir.mkdir(parents=True, exist_ok=True)

    logger.info(f"Generating carousel in: {carousel_dir}")

    # Load analysis
    with open(args.input) as f:
        analysis = json.load(f)

    # Determine provider
    use_gemini = (args.provider or PROVIDER) != "openai"
    provider_name = "Gemini" if use_gemini else "OpenAI"
    logger.info(f"Using provider: {provider_name}")

    try:
        slides, prompts = generate_all_slides(analysis, carousel_dir, use_gemini)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        logger.error(f"Carousel generation failed: {e}")
        sys.exit(1)

    # Verify output
    logger.info(f"\nCarousel generated: {carousel_dir}")
    for s in slides:
        size_kb = Path(s).stat().st_size / 1024
        logger.info(f"  {Path(s).name}: {size_kb:.0f}KB")

    # Output path for pipeline chaining
    print(str(carousel_dir))
    return carousel_dir


if __name__ == "__main__":
    main()
