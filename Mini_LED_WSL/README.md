Mini_LED_WSL

This directory is a dedicated Windows-side bundle for syncing the MoViNet
training/export workflow into WSL.

Contents:
- `MoViNet_A0/train_movinet_a0.py`
- `MoViNet_A0/split_dataset.py`
- `MoViNet_A0/export_movinet_a0.py`
- `MoViNet_A0/README.md`
- `MoViNet_A0/requirements.txt`
- `MoViNet_A0/data/raw_videos_ready/desktop`
- `MoViNet_A0/data/raw_videos_ready/video`
- `MoViNet_A0/data/raw_videos_ready/mixed`
- `MoViNet_A0/data/splits_h264`
- `MoViNet_A0/exports`
- `MoViNet_A0/logs`
- `MoViNet_A0/runs`

Recommended one-shot WSL copy pattern:

```bash
mkdir -p ~/projects/Mini_LED
cp -r /mnt/e/CodeX/Mini_LED_WSL/MoViNet_A0 ~/projects/Mini_LED/
```

After copying, the target layout will be:

```text
~/projects/Mini_LED/MoViNet_A0
```

If you want to refresh an existing WSL project in place instead of copying the
whole directory again:

```bash
cp /mnt/e/CodeX/Mini_LED_WSL/MoViNet_A0/*.py ~/projects/Mini_LED/MoViNet_A0/
cp /mnt/e/CodeX/Mini_LED_WSL/MoViNet_A0/README.md ~/projects/Mini_LED/MoViNet_A0/
cp /mnt/e/CodeX/Mini_LED_WSL/MoViNet_A0/requirements.txt ~/projects/Mini_LED/MoViNet_A0/
mkdir -p ~/projects/Mini_LED/MoViNet_A0/data/raw_videos_ready
cp -r /mnt/e/CodeX/Mini_LED_WSL/MoViNet_A0/data/raw_videos_ready/* ~/projects/Mini_LED/MoViNet_A0/data/raw_videos_ready/
```

Use this bundle as the single source for files that need to be refreshed into
WSL, instead of copying from scattered project locations.
