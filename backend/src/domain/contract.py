"""Input contract for 人行缓坡积雪消退延迟补测."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-snow-melt-gpd'
TITLE = '人行缓坡积雪消退延迟补测'
METHOD = 'POT 广义帕累托尾部拟合'
TEAM = '静禾社区养护站八人冬季观测班，管理六个普通人行缓坡测试区'
WORKFLOW = '观测班用固定摄像刻度和人工复测记录积雪消退到半覆盖所需分钟。平均用时淹没慢消退尾部，极少记录的典型时段常被跳过，同一区段多个相近候选又会造成重复录像核查。'
DOWNSTREAM = '按异常消退概率交接待补测区段和监测窗口，在容量内优先覆盖不同区段的慢消退样本。'
RESOURCE = 'walking-ramp-snow-melt-trials'
SAMPLE_FILE = 'jinghe-snow-melt-checks-J9.csv'
MIN_ROWS = 35


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    ramp_sector: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    exposure: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    elapsed_minutes: float = Field(ge=1, le=1440)
    starting_snow_cm: float = Field(ge=0.5, le=60)
    # False when observation stopped before snow melted to half coverage: the
    # elapsed minutes are then a right-censored lower bound, not a completion time.
    melt_complete: bool = True


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    tail_quantile: float = Field(0.69, ge=0.60, le=0.84)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows
