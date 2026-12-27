# 实验索引

[首页](../README.md) · [固件模拟结果](../evidence/baseline.json) · [带宽表](../evidence/targets.csv) · [前期报告与资料来源](baseline.md)

## 4K 的问题首先是模式可达性

在 [liveview.py](../grlab/liveview.py) 查 `mode_check`，在基线 JSON 查 `liveview.dispatch`。选择值是该函数的输入，模式索引是返回值。两者都不代表帧率。

| 用途 | 选择值 → 索引 | 有效尺寸字段 | 最先要验证的事 |
|---|---|---|---|
| UHD 候选 | 29 → 10，30 → 11 | 6000×4000 | 录像状态能否进入，能否输出 24/30 个独立帧 |
| 全视角候选 | 6、22、38 → 4，17、27、36 → 16 | 2000×800 | 3×5 取样的实际视野，颜色排列，连续帧 |
| 方形及 FHD 裁切 | 1、2、4、35 → 3，8、33 → 15 | 2000×1126 | 裁切起点、帧间隔、每列跨度与有效高度 |

`map_trial` 在合成子对象上执行固件片段。模式 12 虽然名义范围达到 6000×4000，有效尺寸字段只有 6000×2000。按原始行数筛选，它不到 UHD 的 2160 行。索引 10、11 通过的仅是几何筛选。若读出必须走全分辨率，先核对传感器和 ISP 的时序，不要把它们当作用户要求的 RAW 输出尺寸。

`pitch_comparison` 验证 IIIx 的索引 18 越界，IV Kb636 的索引 18 则是 1×1 间距。`checks.video_probe` 只测码率与显示相关数据表。`evidence/codecs.json` 的 UHD 数据来自主机 x264。三者都不能证明 IIIx 的机内编码器能录 4K。普通曲线和 Log 需要分别跟踪录影路径，目标为原生 3840×2160。

## RAW 连续性与真实位深

| 实验位置 | 已观察到 | 未覆盖 |
|---|---|---|
| `liveview.one_shot` | 一次请求、24 个合成事件，仅首个触发 | 真实任务能否重复请求和及时释放 |
| `liveview.diagnostic_size` | 模式 4 诊断请求 2,494,464 bytes，描述符为 3072×809，差 9216 bytes | 真实内存边界、额外三行的含义 |
| `liveview.scan`、`virtual.run` | 四槽选择，主机填充、读出并立即释放 | 并发、背压、写卡延迟、重复帧 |
| `bayer.regrid` | 模式 4 横向按 Bayer 相位保留 3/5 原样本 | 镜头视角、混叠与实际 CFA 起点 |
| `feasibility.low_bit_probe` | 三种尺寸分别测试 10/12/14 位，并构造低两位为零的反例 | 感光元件精度和机内打包顺序 |
| `budget.backlog` | 60 秒、每 2 秒停写 100 ms 的理想队列 | 机身可用缓冲容量与真实写入波动 |

当前格式值 5 按 2048 样本、3072 bytes/行估算为每样本 12 位。不能由此推断 ADC 精度，也不能把静态 14 位 DNG 当作影片路径的证据。确认 14 位需要查清去马赛克之前的数据来源、位元布局和处理阶段。低位有变化也可能来自噪声或处理。

全视角需要固定机位的 3∶2 静态 DNG 作为边界参照。取帧成功应同时记录序列号、单调时间戳、独立曝光次数及丢失情况。合成帧率和主机运行耗时不能替代机身计时。任何真机测量都应单独标记机型、固件、卡、曝光和试验条件。

## 如何复现

在项目根目录执行。快速检查和固件重放不需要网络或第三方 Python 库。本次环境为 Python 3.12、NumPy 2.3.5、FFmpeg 7.1.6、LibRaw 0.21.4。新输出请使用新文件名。

```sh
python3 run.py check
python3 run.py replay
python3 -m unittest discover -s tests -v
python3 run.py --card 50
python3 run.py csv --card 50 > local/card50.csv
```

`check` 对照两个原始固件成员、三个序列的串联摘要和九行预算。`replay` 在内存重建色彩、曝光与 ND 实验并逐项比较基线。默认 57 MB/s 是[第三方实测参照](https://www.digitalkamera.de/Testbericht/Testbericht_Ricoh_GR_IIIx/12718.aspx?page=1)。预算预留 20%。CSV 的停写实验使用未扣余量的输入速度，独立于预算列。所有速率按十进制 MB 计。原有 [84 行比较表](../evidence/bandwidth.csv) 保留较大尺寸和假设压缩率，供历史对照。

### 可选的图像测试

以下示例在 macOS 或 Linux 使用虚拟环境。Windows 将 `.venv/bin/python` 换成 `.venv\Scripts\python.exe`。如已安装 NumPy，可直接运行后面三条。重建三个序列额外需要约 151 MB 磁盘空间。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py depths
.venv/bin/python -m grlab.virtual local/inputs/gr3x_v171.zip --folder local/replay-dng
.venv/bin/python -m grlab.bayer
```

`local/samples/` 内有 3 组 12 位 RGGB 合成 DNG，每组 24 帧。按序号以 24 fps 导入。不要用这组数据判断相机色彩。参考结果在 [virtual-results.json](../evidence/virtual-results.json) 和 [dng-tests.json](../evidence/dng-tests.json)。

如系统已有对应的原生库，使用 `python3 -m grlab.bayer --libraw` 验证 LibRaw 导入，或用 `python3 -m grlab.validate_clips local/samples` 经 libtiff、FFprobe 和 FFmpeg 核对。libtiff 可能提示不认识 51044 帧率标签。首帧精度以原始 strip 为准，详见 [independent.json](../evidence/independent.json)。主机 FFV1 与 x264 实验可用 `python3 -m grlab.codec_trials --gr3x local/inputs/gr3x_v171.zip --out local/host-codecs.json` 复现。

### 既有色彩与 ND

主入口为 [lab.py](../grlab/lab.py)。`recipes.py` 对应 Cinema，`logv2.py` 对应曲线，`video171.py` 与 `bench.py` 对应手动曝光和影片 ND。`local/luts/` 的两个 33³ 转换只供本实验的 GR-Log v2 中性模型使用。不要用于 Cinema 或 RAW。可在新目录重新生成。

```sh
python3 -m grlab.lab local/inputs/gr3x_v171.zip local/inputs/gr4_v121.zip --out local/trial.json --luts local/new-luts
```

前期的 [光学测试图](../optical/ND-AA-target.svg) 和 [比较工具](../optical/compare_clips.py) 用来对比相同曝光下的原始 1080p 片段。只有模拟 ND 请求通过了测试，光学动作及影片 AA 未实测。

### 工作副本

Git 标签 `baseline-171` 指向整理后的上轮实验，含源代码和参考结果。单独复制 Git 历史不会带走 `local/`。若只保留源代码，可先运行 `python3 run.py` 和 `python3 -m unittest discover -s tests -p test_feasibility.py`。授权与上游项目见 [NOTICE](../NOTICE) 和前期报告。
