# Carousel Growth Engine

Autonomous TikTok and Instagram carousel generation engine. Takes trending content from Trend Jack Engine (or any URL), generates viral 6-slide carousels via Gemini image API, publishes to TikTok + Instagram via Upload-Post API, and iteratively improves through a data-driven learning loop.

## Pipeline

```
TRENDS → ANALYZE → GENERATE → VERIFY → PUBLISH → LEARN
```

1. **Input** — Takes evaluated trends from Trend Jack Engine (`evaluated_*.json`) or any website URL
2. **Analyze** — Playwright scrapes the URL for brand info, colors, features, competitors, niche detection
3. **Generate** — Gemini API creates 6 visually coherent slides (768x1376, 9:16 JPG)
4. **Verify** — Auto-checks slides for text legibility, no bottom-20% text, quality
5. **Publish** — Upload-Post API pushes to TikTok + Instagram simultaneously with trending music
6. **Learn** — Analytics feedback loop improves hooks, timing, and visual style over time

## Setup

```bash
git clone https://github.com/ChiragC0des/carousel-growth-engine.git
cd carousel-growth-engine

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your API keys

# Run from Trend Jack Engine output
python3 scripts/run_pipeline.py --input ../trend-jack-engine/output/evaluated_latest.json

# Run from URL
python3 scripts/run_pipeline.py --url https://example.com

# Run individual stages
python3 scripts/run_pipeline.py --analyze-only --url https://example.com
python3 scripts/run_pipeline.py --generate-only --input analysis.json
python3 scripts/run_pipeline.py --publish-only --carousel-dir output/carousels/latest
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | Yes | Gemini API key (free at https://aistudio.google.com/app/apikey) |
| `UPLOADPOST_TOKEN` | Yes* | Upload-Post API token (free at https://upload-post.com) |
| `UPLOADPOST_USER` | Yes* | Upload-Post username |
| `PROVIDER` | No | AI provider: `google` (default) or `openai` |
| `OPENAI_API_KEY` | No | OpenAI API key (if not using Gemini) |
| `MIN_SCORE` | No | Minimum ad score to process (default: 7) |

*Required for publishing. Both Gemini and Upload-Post have free tiers.

## 6-Slide Narrative Arc

Every carousel follows this proven structure:

| Slide | Purpose | Content |
|-------|---------|---------|
| 1 | **Hook** | Stop the scroll — bold claim, question, or pain point |
| 2 | **Problem** | Agitate the pain the audience feels |
| 3 | **Agitation** | Make it worse — show what they're missing |
| 4 | **Solution** | Introduce the answer |
| 5 | **Feature** | Show the product/service in action |
| 6 | **CTA** | Clear call-to-action with urgency |

## Scripts

| Script | Purpose |
|--------|---------|
| `scripts/run_pipeline.py` | Full pipeline orchestrator |
| `scripts/analyzer.py` | Playwright URL analyzer — brand, content, competitors |
| `scripts/slide_generator.py` | Gemini-powered 6-slide carousel generator |
| `scripts/publisher.py` | Upload-Post API publisher (TikTok + Instagram) |
| `scripts/analytics_learner.py` | Fetch analytics, update learnings.json |
| `scripts/trend_input.py` | Adapter: converts Trend Jack output to carousel input |
| `scripts/utils.py` | Shared utilities (image checks, env loading) |

## Learning System

After every publish cycle, the engine:

1. Fetches per-post analytics from Upload-Post API
2. Correlates hook styles, visual patterns, and timing with engagement
3. Updates `output/learnings.json` with:
   - Best performing hook styles (question vs bold claim vs pain point)
   - Optimal posting times per day/hour
   - Visual style performance correlation
   - Engagement rate trends
   - Platform-specific differences (TikTok vs Instagram)

Over time, carousel #30 dramatically outperforms carousel #1.

## Integration with Trend Jack Engine

The Carousel Growth Engine is designed to be the **Stage 3+** of the Trend Jack pipeline:

```
Trend Jack (Fetch → Evaluate) → Carousel Engine (Analyze → Generate → Publish)
```

Feed the evaluated trends JSON directly:

```bash
# In trend-jack-engine directory
python3 scripts/run_pipeline.py

# Then in carousel-growth-engine directory
python3 scripts/run_pipeline.py --input ../trend-jack-engine/output/evaluated_latest.json
```

Or chain them in a single cron:

```bash
#!/bin/bash
cd /home/ubuntu/projects/trend-jack-engine && python3 scripts/run_pipeline.py --fetch-only --evaluate-only
cd /home/ubuntu/projects/carousel-growth-engine && python3 scripts/run_pipeline.py --input ../trend-jack-engine/output/evaluated_latest.json
```

## License

MIT
