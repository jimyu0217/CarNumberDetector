"""
01_download_dataset.py
從 Roboflow Universe 下載台灣車牌偵測與字元辨識資料集
"""

import os
import sys
from pathlib import Path

def get_api_key():
    """從環境變數取得 Roboflow API Key"""
    api_key = os.environ.get("ROBOFLOW_API_KEY")
    if not api_key:
        print("=" * 60)
        print("  找不到 ROBOFLOW_API_KEY 環境變數")
        print("=" * 60)
        print()
        print("請先設定你的 Roboflow API Key：")
        print()
        print("  Linux/macOS:")
        print('    export ROBOFLOW_API_KEY="你的_API_KEY"')
        print()
        print("  Windows (CMD):")
        print('    set ROBOFLOW_API_KEY=你的_API_KEY')
        print()
        print("  Windows (PowerShell):")
        print('    $env:ROBOFLOW_API_KEY="你的_API_KEY"')
        print()
        print("取得 API Key: https://app.roboflow.com/settings/keys")
        print()

        # 也允許直接輸入
        api_key = input("或直接在此輸入 API Key（按 Enter 跳過）: ").strip()
        if not api_key:
            sys.exit(1)

    return api_key


def download_dataset(api_key, workspace, project_name, version, save_dir, export_format="yolov8"):
    """下載指定的 Roboflow 資料集"""
    from roboflow import Roboflow

    print(f"\n{'=' * 60}")
    print(f"  正在下載: {project_name} (v{version})")
    print(f"  匯出格式: {export_format}")
    print(f"{'=' * 60}\n")

    rf = Roboflow(api_key=api_key)
    project = rf.workspace(workspace).project(project_name)
    dataset = project.version(version).download(
        export_format,
        location=str(save_dir)
    )

    print(f"\n[完成] 資料集已下載到: {save_dir}")
    print(f"   data.yaml 路徑: {save_dir / 'data.yaml'}")

    return dataset


DATASETS = [
    {
        "name": "車牌偵測",
        "description": "~3,360 張台灣車牌圖片 + bounding box 標註",
        "workspace": "jackresearch0",
        "project": "taiwan-license-plate-recognition-research-tlprr",
        "version": 7,
        "save_dir": "plate_detection",
    },
    {
        "name": "字元辨識",
        "description": "台灣車牌字元（英文字母 + 數字）",
        "workspace": "jackresearch0",
        "project": "taiwan-license-plate-char-recognition-research",
        "version": 1,
        "save_dir": "char_recognition",
    },
]


def main():
    api_key = get_api_key()

    base_dir = Path(__file__).parent / "datasets"
    base_dir.mkdir(exist_ok=True)

    total = len(DATASETS)
    for i, ds in enumerate(DATASETS, 1):
        print("\n" + "=" * 60)
        print(f"  [{i}/{total}] 下載{ds['name']}資料集")
        print(f"  來源: {ds['workspace']}")
        print(f"  內容: {ds['description']}")
        print("=" * 60)

        save_dir = base_dir / ds["save_dir"]
        try:
            download_dataset(
                api_key=api_key,
                workspace=ds["workspace"],
                project_name=ds["project"],
                version=ds["version"],
                save_dir=save_dir,
                export_format="yolov8",
            )
        except Exception as e:
            print(f"\n[錯誤] 下載{ds['name']}資料集失敗: {e}")
            print("   請確認 API Key 是否正確，或到網頁手動下載：")
            print(f"   https://universe.roboflow.com/{ds['workspace']}/"
                  f"{ds['project']}/dataset/{ds['version']}")

    # ===== 完成 =====
    print("\n" + "=" * 60)
    print("  資料集下載完成！")
    print("=" * 60)
    print()
    print("下一步：執行 python 02_train.py 開始訓練模型")
    print()


if __name__ == "__main__":
    main()
