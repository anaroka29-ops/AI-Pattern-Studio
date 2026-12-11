# AI Pattern Studio – multi-family starter

This is a starter implementation with automatic image classification and basic parametric blocks for several garment families.

## Deploy
- Upload all files while preserving the `static/` folder.
- Set `GEMINI_API_KEY` in the hosting provider's secret/environment variables.
- Optional: set `GEMINI_MODEL` to a currently supported Gemini vision model.
- Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`

## Important limitations
This is not a production-validated pattern drafting system. The current block geometries are simplified foundations. The requested seam allowance is represented as a basic visual guide and is not a true contour-normal offset on complex curves. Specialized pattern engineering, fit validation, nested grading, PDF tiling, and physical toile tests are still required. Never cut final fabric from an untested draft.
