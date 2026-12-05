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

把本目录两个 Python 文件放在同一个目录，在 Atlas 上对一份独立的 XR-1 训练检出目录执行：

~~~bash
python3 patch_loader.py /path/to/isolated-xr1
~~~

复用原混训的启动器和数据配置，令 `XR1_DIR` 指向此隔离检出目录，传入覆盖参数 `++data.params.train_datasets.piper_step_flag_manifest=/mnt/panhe/piper-step-flags-v1.json`。保持 `step_prompt=false`，从原混训 step18000 加载模型权重，重新初始化优化器。先用相同的设备和 batch 拓扑做短跑并保存检查点。启动日志应包含 `Piper Step Flag: ... selected anchors with a two-frame boundary`，证明经过实际索引抽样后仍有正样本。零正样本会在数据集初始化时退出。

加载器只替换匹配到的 Piper 样本的 Flag 标签来源。NERO 标签、Dwell Filter、动作维数和推理协议沿用原实现。未匹配 Piper 样本仍屏蔽槽 8。这一实验先比较原混训与补 Flag 版的边界漏检、误触发和水温退出后再次下降的次数。
