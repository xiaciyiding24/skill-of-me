# 本地离线大模型：调用方式与接口规范

配置全部走环境变量，**密钥与地址都不写进 `config/`**。默认连本机 `127.0.0.1`，
材料不出这台机器。

```
DANGJIAN_LLM=1                    # 总开关，设 0 就整条链路关闭
DANGJIAN_LLM_BASE_URL=http://127.0.0.1:11434/v1
DANGJIAN_LLM_MODEL=qwen2.5:7b-instruct
DANGJIAN_LLM_EMBED_MODEL=bge-small-zh-v1.5
DANGJIAN_LLM_API_KEY=             # 本地服务一般留空；Ollama 允许任意占位
DANGJIAN_LLM_TIMEOUT=120
```

## 一、四条硬约束

1. **只连本机。** `DANGJIAN_LLM_BASE_URL` 的主机名必须在 `127.0.0.1` / `localhost` / `::1` 里，
   写公网地址直接抛错拒绝。这台机器上的学习材料不该发到任何外部服务。
2. **只用标准库。** `core/offline_llm.py` 用 `urllib` 打本地 HTTP，不引 `requests`——
   core 其它模块都是零第三方依赖，这里破例就没法在裸 Python 上跑了。
3. **没配就降级，不报错刷屏。** `status()` 区分四种状态，别把"没配"说成"坏了"：

   | state | 含义 | 该做什么 |
   |---|---|---|
   | `disabled` | `DANGJIAN_LLM=0` | 有意关闭，正常 |
   | `misconfigured` | 地址指向公网或非法 | 改回环回地址 |
   | `unreachable` | 配了但连不上 | 起服务，或用 `rag --action build` 只建词法索引 |
   | `ready` | 通了 | 正常用 |

4. **密钥只从环境变量读。** 与 Dify 的处理一致，不进配置文件、不进产物、不进日志。

## 二、支持的本地服务

统一按 **OpenAI 兼容接口**调用，换后端只需改 `DANGJIAN_LLM_BASE_URL` 和 `DANGJIAN_LLM_MODEL`。

| 服务 | 默认端口 | 端点 | 离线启动 |
|---|---|---|---|
| **Ollama**（推荐默认） | `11434` | `/v1/chat/completions`、`/v1/embeddings` | `ollama serve` |
| **llama.cpp server** | `8080` | 同上 | `llama-server -m model.gguf --port 8080` |
| **vLLM** | `8000` | 同上 | `vllm serve <model> --port 8000` |
| **LM Studio** | `1234` | 同上 | 界面点「Start Server」 |

断网前先把权重拉好：`ollama pull qwen2.5:7b-instruct`、`ollama pull bge-small-zh-v1.5`。
运行时不会去网上拉任何东西。

## 三、接口规范

### 3.1 对话生成

```http
POST {base_url}/chat/completions
{"model": "<模型名>", "messages": [{"role": "system", "content": "..."},
 {"role": "user", "content": "..."}], "temperature": 0.1, "max_tokens": 1024, "stream": false}
```

- 返回取 `choices[0].message.content`。
- `finish_reason == "length"` 时**不会静默截断**，会在正文末尾追加
  「（本地模型输出被 max_tokens 截断，以上为前半段）」——半截话不能当完整答案交出去。
- `temperature` 默认锁 0.1：要的是"照着检索到的原文写"，随机性一高，
  模型就会把原文改写成它自己的说法，等于绕过「要点必须是原文摘录」这条铁律。

### 3.2 向量嵌入

```http
POST {base_url}/embeddings
{"model": "<嵌入模型名>", "input": ["段落1", "段落2"]}
```

- 返回 `data[i].embedding`，按 `index` 排序。
- 一次传多条，服务端批量算：段子上千条时少一次往返就少一次等待。
- 返回条数与请求条数对不上直接报错，不拿半截向量凑。

### 3.3 模型列表

```http
GET {base_url}/models
```

`status()` 用它判断 `DANGJIAN_LLM_MODEL` 指定的模型在不在服务上；不在会列出可用模型名。

## 四、系统提示词：为什么不能省

`core/offline_rag.py` 的 `SYSTEM_PROMPT` 写了六条硬约束，删一条就会破防：

| 约束 | 不写会怎样 |
| --- | --- |
| 每条要点后标 `[编号]` | 模型自说自话，出处全丢，无法核对 |
| 要点是原句摘录，不改写 | 变成模型自己的概括，铁律 2 破防 |
| 没有的写进「待补充」 | 模型用训练知识补，直接违反铁律 1 |
| 数字日期届次原文照抄 | 模型自行换算，材料里出现错数字 |
| 不确定写「原文未明确」 | 逼着模型编 |
| 正式材料语气 | 输出没法直接用 |

另外，**生成层还有一道兜底**：即使模型不听话，`_extract_citations()` 也会把
没有合法 `[编号]` 的行整行丢掉（只放行 Markdown 标题和整行加粗的小节名）。
一行都不剩就判为 `rejected`，退回原文直出——模型编的内容进不了成品。

## 五、小模型补偿

7B–14B 本地模型常见三个短板，用流程补：

| 短板 | 补偿 |
| --- | --- |
| 长文理解弱 | 一次只喂 5 段（`TOP_K_FINAL=5`），每段 600 字 |
| 容易编造 | 强制 `[编号]`，无编号的行整行丢弃 |
| 输出被截断 | `max_tokens` 调大；或先出要点、再出出处，分两轮要 |

## 六、自检清单

- [ ] `cli.py rag --action status` 里 `llm.state` 是 `ready`。
- [ ] `llm.model_present` 为真，或按提示用 `DANGJIAN_LLM_MODEL` 改对。
- [ ] 拔网线后 `rag --action ask` 仍能返回答案。
- [ ] `rag --action build` 后 `index.with_vectors` 为真（向量路已生效）。
- [ ] 服务只监听 `127.0.0.1`，未绑定 `0.0.0.0` 对外暴露。

任一项不通过，按 `references/offline-rag.md` 的排障表查。
