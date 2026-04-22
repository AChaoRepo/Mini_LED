This directory is intentionally left empty in the Windows WSL sync bundle.

Generate split files inside WSL with:

```bash
python split_dataset.py \
  --raw-dir data/raw_videos_ready \
  --output-dir data/splits_h264 \
  --train-ratio 0.7 \
  --val-ratio 0.15 \
  --test-ratio 0.15
```
