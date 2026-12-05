# Piper Step Flag 实验

原 step18000 的 2,603 条 Piper 训练轨迹均缺 `source.step_index`，所以原版的 Piper 样本没有监督动作槽 8。Atlas 上另外核对过的 138 条测量子任务片段有文本阶段标签，片段内没有 `task_index` 切换。它们可用于阶段文本训练。这一分支只接入可核对的真实跨步标签。

## 在 Atlas 审计

基于 V2 manifest 逐个读取混训的上游源 JSON。脚本按来源报告真实 `source.step_index` 的覆盖、任务内变化及其他候选字段。只在训练 JSON 与源 JSON 的动作、状态、帧数完全一致，原始 episode 路径相同且标签无冲突时自动对齐。保留原轨迹，不把摄像头回放的 fallback 值、静态 `task_index` 或视频结束强制当边界。验证或测试拆分的来源不自动导入。

~~~bash
python3 piper_step_flag.py \
  --v2-manifest /mnt/wzh/dataset/xr1_piper_left_v2_20261110/v2_manifest.json \
  --piper-root /mnt/panhe/dataset/xr1_ee_sb_mix_20261125/piper_v2 \
  --output /mnt/panhe/piper-step-flags-v1.json
~~~

没有核对通过的轨迹时，命令报告来源统计并且不生成训练文件。如果有真实标签保存在其他格式里，需要按原始 episode 和帧轴核对后，将确认的边界写成同一 JSON 结构。`boundaries` 使用训练帧零基索引，每项表示新阶段第一帧。动作、状态和帧数指纹使用 `trajectory_hash`。

## 接入短跑

若上游只有整段子任务编号，可从现有视频人工标出阶段完成帧，再训练 Piper 的完成 Flag：

~~~bash
python3 review_flags.py prepare --output /mnt/panhe/piper-flag-review --clips
~~~

这条命令从候选 Piper 训练集中按阶段最多选四条唯一匹配的成功测量片段，生成 `review.tsv`。带 `--clips` 时需要 FFmpeg；省略此参数会打印原始视频及起始帧索引。短片从轨迹末尾往前取 65 帧。若完成事件更早，可用新的输出目录及更大的 `--tail-frames` 重做。

把画面中子任务确认完成的第一帧写入 `completion_frame`，使用训练 episode 的零基帧号。短片播放器的零基帧号加上 `clip_first_episode_frame` 就是训练帧号。完成后必须还有至少两帧实际数据（包含完成帧），无法判断的行留空。这里训练的是人工核对的子任务完成边界。

已获分配卡后启动 300 步短训。以下是八卡示例：

~~~bash
ASCEND_RT_VISIBLE_DEVICES=0,1,2,3,4,5,6,7 \
  bash train_atlas.sh /mnt/panhe/piper-flag-review/review.tsv
~~~

启动器先验证标注表，再建立隔离 XR-1 工作目录并在 tmux 挂载训练。空标注表在载入模型和分配 NPU 前退出。采样后零有效 Piper 正例也会退出。若 `nero-step-prompt-formal` 还在同一台 Atlas 上运行，请先核对其卡分配。此启动器不会结束已有任务。

如果已经从上游审计直接获得逐帧标签，可用以下手动入口：

把本目录两个 Python 文件放在同一个目录，在 Atlas 上对一份独立的 XR-1 训练检出目录执行：

~~~bash
python3 patch_loader.py /path/to/isolated-xr1
~~~

复用原混训的启动器和数据配置，令 `XR1_DIR` 指向此隔离检出目录，传入覆盖参数 `++data.params.train_datasets.piper_step_flag_manifest=/mnt/panhe/piper-step-flags-v1.json`。保持 `step_prompt=false`，从原混训 step18000 加载模型权重，重新初始化优化器。先用相同的设备和 batch 拓扑做短跑并保存检查点。启动日志应包含 `Piper Step Flag: ... selected anchors with a two-frame boundary`，证明经过实际索引抽样后仍有正样本。零正样本会在数据集初始化时退出。

加载器只替换匹配到的 Piper 样本的 Flag 标签来源。NERO 标签、Dwell Filter、动作维数和推理协议沿用原实现。未匹配 Piper 样本仍屏蔽槽 8。这一实验先比较原混训与补 Flag 版的边界漏检、误触发和水温退出后再次下降的次数。
