from __future__ import annotations

import csv
import io
import os
import shutil
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace

from flask import Flask, abort, render_template, request, send_file, send_from_directory, url_for

from upscale import process

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
JOBS = Path(os.environ.get("TMPDIR", "/tmp")) / "image-upscaler-jobs"
JOBS.mkdir(exist_ok=True)


def extract_urls(text: str, uploaded) -> list[str]:
    values = text.splitlines()
    if uploaded and uploaded.filename:
        values += uploaded.read().decode("utf-8-sig", errors="replace").splitlines()
    urls: list[str] = []
    for line in values:
        value = line.split(",", 1)[0].strip().strip('"')
        if value.startswith(("https://", "http://")) and value not in urls:
            urls.append(value)
    return urls


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/process")
def run_job():
    urls = extract_urls(request.form.get("urls", ""), request.files.get("file"))
    if not urls:
        return render_template("index.html", error="Добавьте хотя бы одну корректную HTTP(S)-ссылку."), 400
    if len(urls) > 1000:
        return render_template("index.html", error="За один запуск можно обработать до 1000 изображений."), 400

    try:
        scale = float(request.form.get("scale", "2"))
        width_value = request.form.get("width", "").strip()
        width = int(width_value) if width_value else None
        if not 1 <= scale <= 8 or (width is not None and not 16 <= width <= 10000):
            raise ValueError
    except ValueError:
        return render_template("index.html", error="Указано неверное значение масштаба или ширины."), 400

    job_id = uuid.uuid4().hex[:12]
    output = JOBS / job_id
    output.mkdir(parents=True)
    args = SimpleNamespace(output=output, scale=scale, width=width, height=None, quality=95, base_url=None)
    rows = []
    workers = min(6, len(urls))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(process, url, args) for url in urls]
        for future in as_completed(futures):
            rows.append(future.result())

    for row in rows:
        if row["status"] == "ok":
            filename = Path(row["result_url"]).name
            row["result_url"] = url_for("job_file", job_id=job_id, filename=filename, _external=True)

    report = output / "results.csv"
    with report.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_url", "result_url", "original_size", "result_size", "status"])
        writer.writeheader()
        writer.writerows(rows)

    successful = [row for row in rows if row["status"] == "ok"]
    return render_template("results.html", rows=rows, successful=len(successful), total=len(rows), job_id=job_id)


@app.get("/jobs/<job_id>/<path:filename>")
def job_file(job_id: str, filename: str):
    if not job_id.isalnum():
        abort(404)
    return send_from_directory((JOBS / job_id).resolve(), filename, as_attachment=False)


@app.get("/download/<job_id>")
def download(job_id: str):
    directory = JOBS / job_id
    if not job_id.isalnum() or not directory.is_dir():
        abort(404)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in directory.iterdir():
            archive.write(path, path.name)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"images-{job_id}.zip", mimetype="application/zip")


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
