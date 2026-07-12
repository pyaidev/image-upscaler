# Image Upscaler

Downloads thousands of images from URLs, enlarges them without changing their aspect ratio, and writes a CSV mapping source URLs to result files or public URLs.

## Install and run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python upscale.py sample_urls.txt --scale 2
```

Use a fixed width or height:

```bash
python upscale.py urls.csv --width 1600 --workers 12
```

If the `output` directory is synchronized with a web server or cloud bucket, supply its public base URL:

```bash
python upscale.py urls.txt --scale 4 --base-url https://cdn.example.com/images
```

The script never stretches an image. If both `--width` and `--height` are supplied, the image is fitted inside that box. Results and errors are recorded in `output/results.csv`.

Note: high-quality Lanczos resampling prevents avoidable degradation but cannot invent details absent from the original. AI super-resolution can be added for that use case.

## Web interface

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
gunicorn app:app --bind 0.0.0.0:8000 --workers 1 --threads 8 --timeout 300
```

Open `http://localhost:8000`. Paste image URLs or upload a TXT/CSV file, choose the scale, and download the generated ZIP archive. Temporary public links are included in the results table and CSV.

## Free Render deployment

The included `render.yaml` contains the build, start, and health-check settings. Push this folder to a GitHub repository, create a Render Blueprint, and connect that repository. Select the free instance.

Free hosting is appropriate for a demonstration only. Its filesystem is temporary and its CPU/RAM limits are too small for reliable processing and permanent storage of thousands of images. Production use should store results in S3-compatible object storage and process jobs in a background queue.
