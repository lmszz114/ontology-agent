"""모델 파일럿 설정 (설계 4단계 2-3). 배포 패키지의 모델 설정에서 작업 몇 개의 모델만 바꾼다."""

from pathlib import Path

import yaml

from common.models import ModelConfig, ModelConfigError, load_model_config

PRESETS_PATH = Path(__file__).parent / "models.yaml"
# 파일럿이 바꿀 수 있는 작업. 원문 생성과 채점은 평가 대상이 아니라 바꾸지 않는다
PILOT_TASKS = {"intake", "diagnosis", "extraction", "normalization"}


def preset_names() -> list[str]:
    return sorted(yaml.safe_load(PRESETS_PATH.read_text(encoding="utf-8"))["presets"])


def pilot_model_config(org: str, preset: str | None) -> ModelConfig:
    """preset이 없으면 배포 패키지의 설정 그대로다. 있으면 그 작업들의 모델만 바꾼다. 단가가 없는 모델은 거부한다."""
    config = load_model_config(org)
    if preset is None:
        return config
    presets = yaml.safe_load(PRESETS_PATH.read_text(encoding="utf-8"))["presets"]
    if preset not in presets:
        raise ModelConfigError(f"정의되지 않은 파일럿 설정이다: {preset} (설정: {sorted(presets)})")
    overrides = presets[preset]
    unknown = set(overrides) - PILOT_TASKS
    if unknown:
        raise ModelConfigError(f"{PRESETS_PATH}: {preset}이 파일럿 대상이 아닌 작업을 바꾼다: {sorted(unknown)}")
    return config.with_tasks(overrides)
