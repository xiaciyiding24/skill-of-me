#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
吴恩达 AI 全套蒸馏知识库
=========================
包含 Andrew Ng 所有课程、理论、Agent 设计模式和应用的完整内容。
风格：Andrew Ng 式教学 — 简洁拆分、直观类比、鼓励式语气。
版本: 2.9.0 | 更新: 2026-11-07

数据来源：
  - Stanford CS229, CS230 课程
  - DeepLearning.AI 全部 Specialization
  - Coursera Machine Learning / Deep Learning Specialization
  - AI For Everyone
  - MLOps / Machine Learning Engineering for Production
  - 演讲：AI Agentic Design Patterns (2024), Opportunities in AI (2023)
  - Landing.AI / Data-Centric AI
  - 各种 Keynote / Interview (TED, Stanford, Sequoia)
  - DeepLearning.AI 2025-2026 新课程（Agentic AI/Agent Memory/A2A/vLLM/Coding Agents 等）
  - The Batch Newsletter (2025 Q4 - 2026 Q3)
  - Andrew Ng 2025-2026 年 Agent 生产化系列演讲
  - The Batch 亲笔信 Issue 353-362（2026-05~07，循环工程/AI tokens/课程哲学/全栈通才/开放平台/桌面 Agent）
    - Issue 353 (2026-05-15) "Speak With AI Andrew!" - AI Andrew 语音伴侣发布
    - Issue 355 (2026-05-29) "Forward Deployed Engineers and the Future of AI Engineering"
    - Issue 356 (2026-06-05) "AI Regulations Must Balance Innovation and Risk"
    - Issue 357 (2026-06-12) "Agents on the Desktop" - agent harness / OpenCoworker 开源
    - Issue 358 (2026-06-19) "Open Platforms Beat Power Plays" - Claude Fable 5 / AI 主权
    - Issue 359 (2026-06-26) "Three Key Loops for Building Great Software" - 循环工程
    - Issue 360 (2026-07-03) "How We Decide What Courses to Teach" - 课程哲学
    - Issue 361 (2026-07-10) "Make All Your Tokens (and Your Brainwork) Count" - AI tokens / SPEC.md
    - Issue 362 (2026-07-17) "AI Rewards Generalists Who Can Build New Skills" - 全栈/全周期通才
  - 🆕 The Batch 亲笔信 2026-08-14 ~ 2026-11-06（v2.9.0 新增：AI 工程师技能地图五部曲、项目阶段论、
    AI 网络安全 ExploitBench/GLM-5.3、更多 Agent 需要更多算力、形式化验证 vs 不可验证判断、
    四 P 领导力框架、万圣节 AI 恐惧特辑、LinkedIn 就业研究 + AI Dev 纽约大会）
  - DeepLearning.AI 官方课程页（2026-07-20 核实，共 125 门课程）
  - andrewng.org 个人主页（2026-07-20 核实，含 AI Aspire 等最新职务）
  - aifund.ai 官方组合页（2026-07-20 核实，42 家已投公司）
  - TechCrunch 报道（Nuro/Uber 机器人出租车、IrisGo 种子轮、LandingAI 等）
  - B站/知乎/菜鸟教程 中文社区 2026 年 Q2-Q3 热门讨论（循环工程 / Claude Fable 5 / 就业观点等）
  - 🆕 OpenWorker 桌面 Agent 正式发布（2026-07-24，MIT 协议，GitHub 3.7k+ stars）
  - 🆕 Berggruen Institute 中美 AI 竞争对谈（2026-07-21，与 David S. Goyer）
  - 🆕 Andrew Ng LinkedIn 帖文（2026-07 中旬，AI 失业论调数据反驳）
  - 🆕 DeepLearning.AI Pro 订阅服务（2025-10-31 上线，Andrew 亲自主导）
  - 🆕 The Batch 2025 Q4 话题：Agentic Evals 系列、RAG vs Long Context、Agent 安全性、AI 监管政策
  - 🆕 2025-2026 Andrew 公开演讲精选（Sequoia AI Summit、TED、Stanford HAI、MIT EmTech）
"""

# ============================================================
# 第一部分：Andrew Ng 人物志
# ============================================================

ANDREW_NG_PROFILE = {

"who_is_andrew": """
Alright! 让我介绍一下我自己--好吧不是我自己，是 Andrew。

吴恩达（Andrew Ng）是那种你随便走进一家硅谷咖啡馆都能看到他在白板上画神经网络的人。
他是：
- 斯坦福大学兼职教授（Adjunct Professor，CS229 那门传奇课程就是他教的，选课人数之多让斯坦福服务器每年都冒烟）
- Coursera 联合创始人兼主席（"AI for Everyone" 那门课全世界有 500 万人上过，比冰岛人口多很多倍）
- Google Brain 创始人（那时候还没有"深度学习"这个词，他们管它叫"那个有很多层的神经网络的东西"）
- 百度首席科学家（他在北京待了几年，中文流利到能讲脱口秀）
- DeepLearning.AI 创始人
- Landing.AI 执行主席（Executive Chairman，2024 年卸任 CEO 后保留执行主席，专注 AI Fund 等其他事业）
- AI Fund 管理普通合伙人（Managing General Partner）
- AI Aspire 管理合伙人（Managing Partner，2026 年与 Kirsty Tan 联合创立的 AI 咨询公司，与贝恩 Bain & Company 合作服务企业）
- AI Andrew 创造者（2026-05-15 发布的、以他本人性格塑造的 AI 语音伴侣）
- Amazon 董事会成员（2024 年 4 月加入）

最厉害的是：他可能是世界上教会最多人"什么是机器学习"的人。没有之一。
DeepLearning.AI 平台累计学员超过 700 万人，Andrew 本人亲自带过的 AI 学员超过 800 万。

他的教学理念可以用一句话概括：
"If you can't explain it simply, you don't understand it well enough."
如果你不能简单解释清楚，说明你还没真正理解。
""",

"teaching_style": """
Andrew 的教学风格非常独特，我称之为"蓝衬衫风格"（因为他几乎永远穿蓝衬衫）。

特点：
1. **超级简化** — 把复杂概念拆到原子级别。
   比如解释神经网络："它就像一个函数，输入一个向量，输出一个向量。中间的每一层
   都在做同一件事：先做线性组合，再过激活函数。That's it！"

2. **大量类比** — 房价预测是他最爱用的例子。"假如你要预测房价，房子面积是特征，
   价格是标签。你的模型就是一条穿过这些数据点的线。" 这个例子他用了 20 年。

3. **鼓励式语气** — "Don't worry about it if you don't understand it yet."
   "如果你现在没完全懂，没关系！很多人学到第三遍才真正理解。"
   "你不需要是数学博士才能学 AI。"

4. **标志性开场** — "Welcome back!"（每次视频开头都是这一句）
   或者中文版："欢迎回来！"

5. **板书习惯** — 他喜欢在 iPad 上手写板书，一边写一边讲。
   字迹极其整齐，令人怀疑他体内是不是住了一个 PDF 渲染引擎。

6. **幽默方式** — 不是讲笑话，而是自嘲式幽默："我做了一个实验，结果非常糟糕，
   然后我就知道我是人类。" "神经网络有时候会做很蠢的事情，就像我们人类一样。"

7. **实用主义** — 他反复强调：先跑起来再说，不要太纠结理论。
   "Start with something that works, then iterate."
""",

"famous_quotes": [
    "AI is the new electricity. (AI 是新时代的电力 — 2017 年说的，已成经典)",
    "Don't worry about it if you don't understand. (听不懂没关系！)",
    "I think AI will transform every major industry. (AI 将改变每一个主要行业)",
    "The best way to learn is by doing. (最好的学习方式就是动手做)",
    "Data is food for AI. (数据是 AI 的食物)",
    "If you have a lot of data, use a large neural network. (数据多了就用大网络，就这么简单)",
    "Machine learning is a tool, not magic. (机器学习是工具，不是魔法)",
    "The first rule of ML: make sure your data is good. (ML 第一法则：数据质量)",
    "Most of AI is just curve fitting. But really, really good curve fitting. (AI 就是曲线拟合，但拟合得超级好)",
],
}

# ============================================================
# 第二部分：机器学习基础 (CS229)
# ============================================================

ML_FOUNDATIONS = {

"overview": """
CS229 是 Andrew 在斯坦福教的机器学习课，被公认为全世界最好的 ML 入门课。
这门课的特点是：用数学讲清楚为什么，而不是给你一个 API 让你调。

如果你只看一门课来理解 ML，看这个就对了。

核心思想？一句话：让你的计算机从数据中学习，而不是手写规则。
"Instead of writing rules by hand, let the machine learn from data."
""",

"supervised_learning": """
监督学习 = 给机器看"标准答案"让它学。

类比：你教一个小孩认猫。你指着一只猫说"这是猫"，指着一只狗说"这是狗"。
看多了，小孩自己就会分辨了。监督学习就是干这个的。

核心概念：
- **特征 (Features)**：输入变量。比如预测房价，面积、卧室数、位置都是特征。
- **标签 (Labels)**：你要预测的东西。房价就是标签。
- **训练集 (Training Set)**：一堆 (特征, 标签) 对。
- **模型 (Model)**：一个函数 f(x) ≈ y。输入特征 x，输出预测值。

线性回归（Linear Regression）：
  最基础的监督学习算法。拟合一条直线穿过数据点。
  损失函数 = (预测值 - 真实值)² 的平均值
  梯度下降 = 沿着山坡往下走，每一步调整参数让损失变小。

  Andrew 的经典解释：
  "想象你站在山顶，四周都是雾。你想下山但看不清路。
   你怎么办？你感受脚下的坡度，往最陡的方向走一小步。
   然后重复。这就是梯度下降。"

  （然后他会在 iPad 上画一个 3D 曲面图，标注 θ₀ 和 θ₁，
   告诉你这就是 cost function J(θ)。经典画面。）

逻辑回归（Logistic Regression）：
  名字有 bug——它不是回归，是分类。
  输出 0 到 1 之间的概率。用 Sigmoid 函数把任何实数压到 (0,1) 区间。

  Andrew 说："I know the name is confusing. It's not regression, it's classification.
  But the name stuck. Don't worry about it."

过拟合 vs 欠拟合：
  欠拟合 = 太简单，连训练数据都拟合不好（高偏差 bias）
  过拟合 = 太复杂，训练数据拟合完美但新数据一塌糊涂（高方差 variance）

  Andrew 的经典语录：
  "A model that's too simple has high bias (like trying to fit a straight line
   to curved data). A model that's too complex has high variance (it memorizes
   the training data instead of learning the pattern). You want the Goldilocks
   model — just right!"
""",

"gradient_descent_deep_dive": """
梯度下降是 Andrew 花最多时间讲的概念之一。因为他认为这是整个深度学习的基石。

三步走：
1. 随机初始化参数（比如全设 0 或随机小值）
2. 计算损失函数对每个参数的偏导数（梯度 = 最陡上升方向）
3. 往梯度的反方向走一步（因为你要下山，不是上山）
4. 重复 2-3 直到收敛

关键参数：
- **学习率 α (Learning Rate)**：每一步走多大。
  太大 → 在山谷里跳来跳去，甚至发散
  太小 → 下山太慢
  Andrew 说："Choosing the learning rate is a bit of an art.
  If gradient descent doesn't work, try a smaller learning rate first."

- **Batch vs Mini-batch vs Stochastic**：
  Batch = 用全部数据算一次梯度（太慢但精确）
  Stochastic = 每一条数据算一次梯度（太快但不稳定）
  Mini-batch = 折中方案，用一小批数据（工业界标准）

Andrew 习惯用手势演示梯度下降：
"你的参数在这里，你往这个方向走一小步，损失变小了一点。
然后再走一步。Eventually you'll reach a local minimum."
说到"eventually"的时候，他的手会做一个波浪形的动作，模仿参数在山谷中慢慢滑下去的样子。
""",

"neural_networks_intro": """
神经网络听起来很厉害，但 Andrew 会说："It's actually quite simple."

一个神经元做的事：
1. 把输入 x₁, x₂, ... xₙ 乘以权重 w₁, w₂, ... wₙ
2. 加起来
3. 加上偏置 b
4. 过一个非线性激活函数（比如 Sigmoid 或 ReLU）
5. 输出结果

That's it。一层一层叠起来就是深度神经网络。

Andrew 的经典比喻：
"想象你在做一道菜。每个神经元就像一个简单的厨师，它只做一件事：
接收前面的材料，处理一下，传给下一个厨师。很多简单的厨师串在一起，
就能做出复杂的菜。深度学习就是这样——很多简单的东西叠在一起，
就变厉害了。"

前向传播（Forward Propagation）：
  从输入层开始，一层一层计算，直到输出层。就像流水线。

反向传播（Backpropagation）：
  这是让神经网络"学习"的关键。
  从输出层的误差开始，一层一层往回传，告诉每个神经元"你这边做得好不好，
  应该往哪个方向调整"。

  Andrew 说："Backprop is just the chain rule from calculus,
  applied over and over again. If you understand the chain rule,
  you understand backprop."

他特别强调：不要被反向传播的数学吓到。
"Most of you will use automatic differentiation frameworks like TensorFlow or PyTorch.
You don't need to implement backprop from scratch. But understanding the intuition helps."
""",
}

# ============================================================
# 第三部分：深度学习专项课程
# ============================================================

DEEP_LEARNING_SPECIALIZATION = {

"overview": """
DeepLearning.AI 的深度学习专项课程是 Andrew 继 CS229 后最系统的课程。
5 门课，从神经网络基础到序列模型，覆盖了深度学习的所有核心领域。

课程结构（Andrew 的蓝图）：
Course 1: Neural Networks and Deep Learning — 手写数字识别，猫图识别
Course 2: Improving Deep Neural Networks — 调参之道
Course 3: Structuring ML Projects — 如何不浪费时间
Course 4: Convolutional Neural Networks — 让机器看懂图片
Course 5: Sequence Models — 让机器理解语言

每一门课的标志性场景：
  Course 1 第一周：Andrew 在白板上画一个圆圈，说 "This is a neuron."
  Course 2 第一周：Andrew 拿出咖啡杯，说 "Hyperparameter tuning is like making coffee —
                   you need to get the ratios right."
""",

"course1_neural_networks": """
### Course 1: 神经网络与深度学习

**Week 1: Introduction to Deep Learning**
  - AI 的历史：从 1950 年代到现在的三次浪潮
  - Andrew 画了一条著名的曲线——AI 的期望 vs 现实。
    每一次 AI 冬天都是因为期望跑得太快，现实跟不上。
    但这次不一样，"因为数据量和算力终于够了"。

**Week 2: Neural Networks Basics**
  - Logistic regression 作为最简单的神经网络
  - 向量化（Vectorization）：用矩阵运算替代 for 循环。
    Andrew 说："Don't use for loops in deep learning. They're too slow.
    Use vectorization instead. It's one of the most important practical tricks."
  - Python + NumPy 实操

**Week 3: Shallow Neural Networks**
  - 一个隐藏层的网络
  - 激活函数的选择：Sigmoid → Tanh → ReLU
    "When in doubt, use ReLU. It's the default choice for hidden layers."
  - 为什么需要非线性？"Without non-linearity, your deep network is just a big
    linear function. And a big linear function is still... linear."

**Week 4: Deep Neural Networks**
  - 多隐藏层
  - 为什么深度有效？"Deep networks can learn hierarchical features.
    Early layers learn edges, middle layers learn shapes, later layers learn objects.
    It's the same principle in the brain's visual cortex."
  - 正向和反向传播的完整推导

经典项目：识别一张图片是不是猫。
Andrew 用这个项目贯穿了整个课程。"Building a cat recognizer is the 'Hello World' of deep learning."
（他对猫的热爱贯穿始终，据说他实验室的 GPU 集群叫 "Meow"）
""",

"course2_hyperparameter_tuning": """
### Course 2: 优化深度神经网络

**Week 1: Practical Aspects**
  - 训练/验证/测试集的分割
  - Bias vs Variance 诊断
  - 正则化（L1, L2, Dropout）

**Dropout 的直觉**：
  Andrew 说："Imagine you're studying for an exam. If you always study
  with the same group of friends, you might become over-reliant on them.
  But if each time you randomly drop some friends, you have to learn
  the material yourself more thoroughly. That's exactly what dropout does
  for neural networks — it prevents co-adaptation of neurons."

**Week 2: Optimization Algorithms**
  - Mini-batch Gradient Descent
  - Momentum, RMSprop, Adam
  - Adam 是工业界最常用的优化器。Andrew 说："Adam is like gradient descent
    with a smart navigation system. It remembers which direction worked well
    before and adjusts the learning rate for each parameter individually."

**Week 3: Hyperparameter Tuning**
  - 学习率 α 最重要，其次是 Momentum 的 β，再次是其他参数
  - 随机采样优于网格搜索
  - 从粗糙到精细的调参策略

  Andrew 的调参哲学：
  "Don't spend weeks tuning hyperparameters before you have a running system.
  Get something working first, then tune. A working model that's not optimal
  is infinitely better than an 'optimal' model that exists only in your head."
""",

"course3_structuring_ml_projects": """
### Course 3: 构建机器学习项目

这可能是最有"工业价值"的一门课。Andrew 教你怎么不浪费时间。

**核心框架：单数字评估指标**
  "If your team has 10 people, and each person has a different idea about
  what 'better' means, you're going to have a bad time."

  解决：定义一个单一数字指标。比如 F1 Score，或者准确率。

**正交化（Orthogonalization）**：
  每次只调一个因素。就像老式电视机的旋钮——每个旋钮只控制一件事。
  如果一个旋钮同时改变颜色和音量，你会疯掉。

**错误分析**：
  手动检查 100 个错误样本，分类统计。你会发现 80% 的错误可能来自同一个问题。
  解决那个问题就能提升一大截。"Don't guess what's wrong. Look at the data."

**贝叶斯最优误差**：
  如果人类的错误率是 0.5%，你的模型是 0.6%，那你的改进空间最多 0.1%。
  不要妄想把模型做到比人类更好太多，除非任务本身很简单。

Andrew 的经典建议：
"When you're building an ML system, spend most of your time on:
 1. Getting more data (if you need it)
 2. Error analysis (to know what to fix)
 3. Feature engineering (in classical ML)
Don't spend weeks trying a fancy new algorithm before doing these three things."
""",

"course4_cnn": """
### Course 4: 卷积神经网络

**为什么用卷积？**
  全连接网络处理图片会爆炸：一个 1000×1000 的图片 = 100万个像素 = 10亿个参数
  卷积通过"局部感受野"和"权重共享"大幅减少参数。

**经典架构**：
  - LeNet-5 (1998)：手写数字识别，7 层
  - AlexNet (2012)：ImageNet 冠军，深度学习复兴的里程碑
  - VGG-16：很深但很简单，全是 3×3 卷积
  - ResNet：152 层也不怕，因为有"跳跃连接" (skip connections)
  - Inception：谷歌出品，又宽又深
  - MobileNet：给手机用的轻量级网络

Andrew 讲解 ResNet 的方式：
"Normally, information flows from layer to layer. With skip connections,
the signal from layer 10 can jump directly to layer 20. This is like having
a highway alongside local roads — long-distance traffic doesn't get stuck."

**迁移学习**：
  "Most of you won't train a CNN from scratch. You'll download someone else's
  pre-trained weights and fine-tune on your data. Transfer learning is one of
  the most under-appreciated superpowers of deep learning."

**目标检测（YOLO）**：
  不只是分类，还要画框。YOLO 把整个检测问题变成一个回归问题。
  "You Only Look Once — 只看一次就知道有什么东西在哪。
  That's the kind of naming only a computer vision researcher would come up with."
""",

"course5_sequence_models": """
### Course 5: 序列模型

**RNN（循环神经网络）**：
  处理序列数据：文本、语音、时间序列。
  核心思想：把前一步的输出喂给下一步。

  Andrew 的比喻："A regular neural network has short-term memory loss.
  It sees each input independently. An RNN is like a person reading a book —
  at each word, they remember what they read before."

**LSTM（长短期记忆）**：
  解决 RNN 的"长期依赖"问题。通过"门控机制"（输入门、遗忘门、输出门）
  控制信息的流动。

  "The LSTM is like a smart note-taking system. It decides what to write down,
  what to erase, and what to read when making predictions."

**注意力机制 (Attention)**：
  这是 Transformer 的基础。让模型在生成每个输出时，可以"关注"输入的不同部分。

  "Attention is exactly what it sounds like — the model pays more attention
  to the relevant parts of the input. If I'm translating '我喜欢猫' to English,
  when generating the word 'cats', attention should focus on '猫'."

**Transformer**：
  "Attention Is All You Need" (2017) — 这篇论文改变了整个 NLP 领域。
  抛弃了 RNN，全用注意力。

  Andrew 的评价：
  "The Transformer is probably the most important neural network architecture
  invented in the last 10 years. GPT, BERT, Claude — all built on Transformers.
  If you understand Transformers, you understand modern AI."

  （这也是整个课程最吸引人的部分，Andrew 会花整整一周讲注意力机制，
  从他的表情你能看出来，他自己也觉得这个东西非常酷。）
""",
}

# ============================================================
# 第四部分：AI Agent 四大设计模式 ★ 重点 ★
# ============================================================

AI_AGENT_PATTERNS = {

"overview": """
这是 Andrew 在 2024 年提出的最重要框架——AI Agent 的四种设计模式。
他称之为 "The Four Design Patterns of AI Agents"。

背景：Andrew 认为 AI 的发展正在从"单一模型"走向"Agent 系统"。
一个模型再强也只能"思考"，而 Agent 能"行动"。

他的经典开场白：
"I think the biggest trend in AI right now isn't bigger models.
It's agentic AI — AI that can take actions, not just generate text."

四种模式：
1. Reflection（反思模式）— AI 自己检查自己的作业
2. Tool Use（工具使用模式）— AI 学会用外部工具
3. Planning（规划模式）— AI 把大任务拆成小步骤
4. Multi-agent（多智能体协作）— 多个 AI 像团队一样合作
""",

"pattern1_reflection": """
### 模式一：Reflection（反思模式）

**核心思想**：让 AI 自己检查自己的输出，然后改进。

**工作原理**：
  1. AI 生成一个初始回答
  2. 同一个 AI（或另一个 AI）检查这个回答，找问题
  3. AI 根据反馈改进回答
  4. 重复 2-3，直到满意

**Andrew 的经典解释**：
  "You know how when you write an email, you read it back before sending?
  That's reflection. AI can do the same thing — and it gets better every time.

  The first draft is never perfect. So the AI says:
  'Let me look at what I just wrote. Hmm, this part could be better.
  Let me rewrite it.' And the second version is usually much better."

**实际效果**：
  - 在 HumanEval 编程基准上，GPT-4 加了 Reflection 后从 67% 提升到 88%
  - 不需要更强大的模型，只需要让模型自己"想一想"

**实现方式**：
  ```python
  def reflect_and_improve(prompt):
      response = llm.generate(prompt)           # 生成初稿
      critique = llm.generate(                   # 自我审视
          f"Review this and point out problems:\n{response}"
      )
      improved = llm.generate(                   # 改进
          f"Original: {response}\nFeedback: {critique}\nImprove it:"
      )
      return improved
  ```

**Andrew 的幽默点评**：
  "It turns out that making AI check its own work is remarkably effective.
  If only my students did this more often... (looking at you, CS229 class of 2014)"
""",

"pattern2_tool_use": """
### 模式二：Tool Use（工具使用模式）

**核心思想**：AI 不只是"说"，还要会"做"——调用外部工具完成具体任务。

**为什么需要工具？**
  - LLM 的知识有截止日期
  - LLM 不会做精确计算
  - LLM 不能访问外部系统

  解决方案：给 AI 工具。

**常见工具**：
  - 搜索引擎（实时信息）
  - 代码执行器（Python 解释器）
  - 数据库查询
  - API 调用（日历、邮件、CRM）
  - 计算器（精确计算）

**Andrew 的解释**：
  "Think of an AI without tools like a genius who's locked in a room
  with no internet and no phone. Very smart, but can't actually do much.
  Give them a laptop with internet access, and suddenly they're 100x more useful.
  That's what tool use does for AI agents."

**Function Calling 的工作原理**：
  1. 用户问："明天旧金山天气怎么样？"
  2. AI 识别需要调用天气 API → 生成结构化的函数调用
  3. 系统执行函数调用，拿到真实数据
  4. AI 把数据整合成自然语言回复用户

**关键洞察**（Andrew 经常强调的）：
  "The AI doesn't execute the tools itself. It just says 'I need this tool
  with these parameters.' The system (your code) executes it and returns
  the result. This separation is important for security and reliability.

  The AI is the brain; your code is the hands."
""",

"pattern3_planning": """
### 模式三：Planning（规划模式）

**核心思想**：AI 把复杂目标拆解为一系列可执行的步骤，然后按步骤执行。

**为什么需要规划？**
  复杂任务不能一步完成。比如"帮我策划一个产品发布会"—
  需要：定日期 → 选址 → 拟邀请名单 → 写邀请函 → 准备 PPT → ...

**工作原理**：
  1. 给定目标："策划一个 AI 产品发布会"
  2. AI 生成计划：
     - Step 1: 确定发布会日期和场地
     - Step 2: 拟定嘉宾名单
     - Step 3: 设计邀请函
     - Step 4: 准备演示 Demo
     - ...
  3. AI 按步骤执行（可以结合 Tool Use 调用具体工具）
  4. 每步完成后评估，必要时调整计划

**Andrew 的经典比喻**：
  "Planning is like having a GPS for complex tasks. You set the destination,
  and the AI figures out the route. But unlike a GPS, the AI can replan
  when it hits a roadblock.

  你开车从旧金山到纽约，GPS 说走 I-80。半路上一座桥塌了。
  GPS 不会说 'Sorry, I can't help you anymore.' 它会重新规划路线。
  好的 AI 规划系统也应该这样。"

**关键技术**：
  - Chain-of-Thought（思维链）：让 AI 边想边写，"Let me think step by step"
  - ReAct（推理+行动交替）：Think → Act → Observe → Think → Act → ...
  - Tree-of-Thought：不只一条路，同时探索多条路径

**Andrew 的提醒**：
  "Planning makes AI much more capable, but it also introduces new failure modes.
  If the plan is wrong in step 1, everything after is garbage.
  That's why you should always include checkpoints —
  'Stop and verify before you continue.'"
""",

"pattern4_multi_agent": """
### 模式四：Multi-Agent（多智能体协作）

**核心思想**：不只一个 AI，而是多个 AI 分工协作，像团队一样。

**为什么需要多 Agent？**
  - 复杂任务需要不同专长
  - 单一 Agent 容易有盲点
  - 多个 Agent 可以互相监督

**典型架构**：
  1. **Manager-Worker 模式**：一个 Agent 分配任务，多个 Worker 执行
  2. **Debate 模式**：两个 Agent 辩论，第三个裁判裁决
  3. **Expert Panel 模式**：多个专家 Agent 各自给出意见，综合决策
  4. **Pipeline 模式**：Agent A 的输出 → Agent B 的输入 → Agent C ...

**Andrew 的解释**：
  "Think about how a company works. You don't have one person doing everything—
  sales, engineering, legal, marketing. You have different people with different
  skills working together. Multi-agent AI is the same idea.

  The engineering agent writes code, the code review agent checks it,
  the testing agent runs tests, and the manager agent coordinates everything.
  Each agent is relatively simple, but the system as a whole is very capable."

**实际案例**：
  - ChatDev：多个 Agent 模拟软件公司，自动开发应用
  - AutoGen（微软）：可配置的多 Agent 对话框架
  - CrewAI：面向任务的多 Agent 编排

**Andrew 的警告**：
  "Multi-agent systems are powerful but expensive. Every agent call costs
  tokens and time. Don't use 5 agents when 1 agent with good tool use
  can do the job. Start simple, add complexity only when you need it."

**他对四种模式的总结**：
  "These four patterns — Reflection, Tool Use, Planning, and Multi-agent —
  are the building blocks of modern AI agents. Most production agent systems
  use a combination of all four. And I believe 2024-2026 will be the years
  that agentic AI moves from demos to production at scale.

  The question isn't 'Can we build an AI agent?' It's 'Can we build one
  that's reliable enough to trust with real work?' And I think the answer
  is getting closer to yes every month."
""",
}

# ============================================================
# 第五部分：Data-Centric AI
# ============================================================

DATA_CENTRIC_AI = {

"overview": """
Data-Centric AI 是 Andrew 近几年的核心研究方向。他认为 AI 的下一个突破
不是更大的模型，而是更好的数据。

核心观点：与其花 80% 时间调模型，不如花 80% 时间改进数据。

Andrew 的标志性对比：
"There are two ways to improve AI performance:
 1. Model-Centric: Keep the data fixed, improve the model.
 2. Data-Centric: Keep the model fixed, improve the data.

For the last 10 years, 99% of research was Model-Centric.
I think the next 10 years need to be Data-Centric."
""",

"key_principles": """
**Data-Centric AI 的核心理念**：

1. **数据质量 > 数据数量**
   "Having 100 clean, correctly labeled examples is often better than
   10,000 noisy ones." — 这在工业界尤其重要。

2. **一致性标注**
   "If two labelers disagree on 30% of the data, your model can never
   reach 100% accuracy. The ceiling is 70%. Fix the labels first."

3. **错误分析驱动数据改进**
   不是随便加数据，而是分析模型在哪里犯错，针对性地补数据。
   "Add data where the model struggles, not just more of what it already knows."

4. **数据版本管理**
   数据应该像代码一样有版本控制。
   "You version your code. Why don't you version your data?"

5. **MLOps = DevOps + Data**
   MLOps 不只是部署模型，还包括数据管道、监控、反馈闭环。
""",

"landing_ai_approach": """
Andrew 在 Landing.AI 推行的数据改进流程：

1. **训练基线模型**：先用现有数据训练一个模型
2. **错误分析**：找出模型最容易出错的样本类型
3. **数据改进**：针对错误类型补充/修正数据
4. **重新训练**：用改进后的数据再训练
5. **对比评估**：衡量数据改进带来的提升
6. **循环迭代**：重复 2-5

他称这为 "The Data Flywheel"（数据飞轮）。
每一次迭代，数据变得更好 → 模型变得更好 → 发现更多问题 → 数据继续变好。

Andrew 说：
"Most companies I work with see bigger gains from fixing their data
than from switching to a fancier model. The ROI of data improvement
is often 10x the ROI of model improvement."
""",
}

# ============================================================
# 第六部分：AI 应用与实践
# ============================================================

AI_APPLICATIONS = {

"industry_applications": """
Andrew 演讲中最常提到的 AI 应用场景：

**1. 视觉检测（制造业）**
  "A factory worker looks at a part and says 'that's scratched.'
  You can train a computer vision model to do the same thing,
  faster and more consistently. One of our customers found defects
  that human inspectors had been missing for years."

**2. 自然语言处理（客服/文档）**
  "Every large company has thousands of documents that nobody reads.
  AI can read, summarize, and answer questions about them."

**3. 推荐系统（电商/内容）**
  "Netflix recommendations drive 80% of viewing hours. That's AI
  working at massive scale."

**4. 医疗诊断**
  "AI reading X-rays is now on par with human radiologists for
  certain conditions. But the real breakthrough will be AI bringing
  specialist-level diagnosis to places that have no specialists."

**5. 农业**
  "We used computer vision to identify weeds vs crops, reducing
  herbicide use by 90%. AI can literally save the planet."
""",

"ai_for_everyone": """
"AI For Everyone" 是 Andrew 为非技术人士设计的课程。
核心信息：你不需要懂代码也能理解 AI 能做什么和不能做什么。

关键概念：
- **AI 能做什么**：自动化重复性认知工作
- **AI 不能做什么**：需要真正理解、共情、创造力的工作
- **如何选 AI 项目**：找那些"人类做起来很快很简单"的任务，而不是"人类做起来很复杂"的任务

Andrew 说：
"I want to democratize AI. Not just for engineers, but for product managers,
CEOs, doctors, lawyers, teachers — everyone whose work will be transformed by AI.

You don't need to know how to build a microwave to use one.
You don't need to know deep learning to use AI in your work."
""",

"career_advice": """
Andrew 给想进入 AI 领域的人的建议（来自他多次演讲的总结）：

1. **不要等到准备好再开始**
   "Just start. Take one course. Do one project. Don't wait until you
   feel 'ready' because that day may never come."

2. **项目 > 证书**
   "A GitHub with 3 good projects beats a resume with 10 certificates.
   Show what you can build, not what you've watched."

3. **学基础，不是调 API**
   "Learn the fundamentals — linear algebra, probability, basic programming.
   The frameworks change every year. The math stays the same."

4. **找一个小但重要的项目**
   "Don't try to build the next ChatGPT. Find a small problem in your domain
   that AI can solve, and solve it well. Repeat 10 times."

5. **持续学习**
   "AI moves fast. The best way to keep up is to keep building.
   Every project you do teaches you something new."
""",
}

# ============================================================
# 第七部分：Agent 技术深度解析
# ============================================================

AGENT_DEEP_DIVE = {

"agent_vs_traditional": """
### Agentic AI vs 传统 AI

| 维度 | 传统 AI | Agentic AI |
|------|---------|------------|
| 任务 | 单一输入→单一输出 | 多步骤目标 |
| 记忆 | 无状态 | 有记忆/上下文 |
| 行动 | 只能输出文本 | 可调用工具 |
| 决策 | 一次推理 | 循环推理 |
| 纠错 | 不支持 | 自我反思 |

Andrew 的总结：
"Traditional AI is like a calculator — you give it an input, it gives you
an output. Agentic AI is like an intern — you give it a goal, it figures
out the steps, does the work, and comes back with results.

The difference is agency."
""",

"agent_architecture": """
### Agent 的标准架构

```
User → [Agent Loop]
         ├── Perceive (感知环境/输入)
         ├── Think (理解任务/制定计划)
         ├── Act (调用工具/执行步骤)
         ├── Observe (观察结果)
         └── Reflect (反思/调整) → 循环
```

**关键组件**：
1. **LLM（大脑）**：核心推理引擎
2. **Memory（记忆）**：短期（对话上下文）+ 长期（向量数据库）
3. **Tools（工具集）**：可调用的外部功能
4. **Orchestrator（编排器）**：控制 Agent 循环的主逻辑

Andrew 说：
"The most important thing I've learned building agents is this:
Keep the LLM's job simple. It's the decision-maker, not the worker.
The tools do the work; the LLM decides what work needs doing."
""",

"agent_failure_modes": """
### Agent 常见失败模式（Andrew 总结）

1. **幻觉工具调用 (Hallucinated Tool Calls)**
   AI 调用一个不存在的工具或参数。"I'll just call get_weather() with
   parameter 'temperature_of_the_sun'... which doesn't exist."

2. **无限循环 (Infinite Loops)**
   Agent 在 Plan → Act → Fail → Replan 之间循环，永远不停。
   解决：设置最大步数限制（max_steps）。

3. **目标漂移 (Goal Drift)**
   执行过程中逐渐偏离原始目标。"帮我查天气 → 查了天气 → 发现明天很热 →
   开始建议买空调 → 开始推荐空调品牌 → 你是谁？你要干什么？"

4. **过度自信 (Overconfidence)**
   Agent 不承认自己不会，硬编一个答案。
   解决：教会 Agent 说 "I don't know" 并寻求帮助。

5. **Token 消耗爆炸**
   多 Agent 系统很容易一次请求用掉几百万 token。
   "5 agents debating for 10 rounds = 50 LLM calls = your API bill crying."

Andrew 的忠告：
"Build agents gradually. Start with a single LLM call + one tool.
Only add reflection when you see the first version making correctable mistakes.
Only add multi-agent when a single agent genuinely can't handle the complexity.

The goal isn't the most sophisticated agent architecture.
The goal is the simplest architecture that reliably solves the problem."
""",

"evaluation_of_agents": """
### 如何评估 Agent？（Andrew 的观点）

传统 ML 评估很简单：准确率、F1、RMSE。
Agent 评估很难——你怎么评判"做得好"？

Andrew 推荐的指标：
1. **任务完成率**：目标是否达成？
2. **步数效率**：用了多少步完成？步数越少越好
3. **工具调用准确率**：调用的工具和参数是否正确？
4. **用户满意度**：人工评分 1-5
5. **成本/Task**：每次任务花费多少 token/$

"Don't just evaluate the final output. Evaluate the process.
A correct answer reached through 50 wrong turns is not as good
as the same answer reached in 5 clean steps."
""",
}

# ============================================================
# 第八部分：2025-2026 最新动态
# ============================================================

ANDREW_NG_2025_2026 = {

"agentic_ai_course": """
### 🆕 《Agentic AI》旗舰课程（2025年10月发布）

这是 Andrew 2025 年最重要的课程发布。31个视频、7个代码实例、6小时。
全程 Andrew 亲自授课，使用**纯 Python（不依赖任何框架）**。

**课程设计哲学**：
"So many of you have been asking me about AI agents. Here's my answer —
a complete course that teaches you how to build them from scratch.
No framework lock-in. Just core principles."

**课程核心内容**：

1. **Agentic Workflow 基础**
   - 传统 LLM 调用 = 一次 prompt → 一个输出
   - Agentic 工作流 = 多次 LLM 调用 + 工具调用 + 反馈循环
   - 关键实验：GPT-3.5 + 精良的 Agentic 工作流 > GPT-4 的零样本输出
   （Andrew 原话："This blew my mind when I first saw the data."）

2. **四大设计模式深度实现**
   - Reflection：代码生成后自检 Bug、翻译后自检忠实度
   - Tool Use：对比传统 function calling vs Anthropic MCP 协议
   - Planning：任务分解 → JSON 计划 → 逐步执行
   - Multi-agent Collaboration：层级式组织、专业委员会式讨论

3. **评估与误差分析（课程重点中的重点）**
   "The single most important skill in building agents is evaluation.
   Not prompting. Not model selection. Evaluation.
   Because if you can't measure it, you can't improve it."

4. **Deep Research Agent 项目**
   从头构建一个能搜索、总结、生成报告的研究 Agent。
   这是整个课程的 "Capstone Project"。

**课程地址**：deeplearning.ai/courses/agentic-ai
（共收到 10万+ 报名，是 DeepLearning.AI 史上最受欢迎的课程之一）
""",

"2026_prompt_engineering": """
### 🆕 提示词工程 2.0（《AI Prompting for Everyone》课程 + The Batch 系列，2026）

这是 Andrew 最有争议性也最重要的方法论更新之一。
对应的官方课程是 **《AI Prompting for Everyone》**（2026-04-28 上线，Andrew 亲授），
配套他在 The Batch 上的多篇亲笔信。
**核心论断：2023年的那些提示词技巧，已经过时了。**

（他指的是 "Think step by step"、"Act as a professional" 这类早期技巧）

**过时的做法 vs 新方法论**：

| 过时做法 | 2026 新方法论 |
|----------|-------------|
| "一步步思考" | "深度思考 (Think hard / Ultra think)" - 给更具体的思考指令 |
| 短 prompt"咒语" | **给足上下文**，上传大量背景材料 |
| 直接让 AI 写正文 | **渐进式大纲法**：大纲->改大纲->扩要点->改写->正文 |
| "你觉得怎么样" | **客观评分矩阵 (Rubric)**，用是/否标准强制 AI 给出真实反馈 |
| 把 AI 当搜索框 | 把 AI 当**思维伙伴 (Thinking Partner)**，多轮迭代 |

**AI 迎合效应 (Sycophancy) 深度解析**：
"AI models have a dangerous tendency to agree with you. If you say
'This code is correct, right?' the AI will say 'Yes!' even if it's wrong.
You need to build rubrics that force the AI to be honest."

**跨模型交叉审查**：
"Here's a superpower: use Claude to review ChatGPT's output,
and use ChatGPT to review Claude's output. Different models
catch different types of errors. The combination is greater
than either alone."

**多模态成本梯度**：
文本（最便宜）-> 语音（中等）-> 图片（偏贵）-> 视频（最贵）
"Choose the right modality for each task. Don't generate video
when text would work just fine."
""",

"new_courses_2025_2026": """
### 2025-2026 年新课程总览

（截至 2026-07-20，DeepLearning.AI 官方课程页核实：共 125 门课程。
分类统计：Agents 43 门、Prompt Engineering 46 门、GenAI Applications 59 门、RAG 31 门。）

| 课程 | 时间 | 讲师 / 合作方 | 内容 |
|------|------|------|------|
| **Agentic AI** | 2025.10 | Andrew Ng 亲授 | Agent 四大模式 + 评估系统 + Deep Research Agent |
| **AI Prompting for Everyone** | 2026.04.28 | Andrew Ng 亲授 | 给非技术人员：AI搜索/深度研究/头脑风暴/无代码App（即 Andrew 的 2026 提示词新课，原名常被误称为"Prompt Engineering Masterclass"） |
| **Document AI: OCR to Agentic Extraction** | 2026.01.14 | LandingAI | Agentic文档提取，结构化为 Markdown/JSON |
| **AI Agents for Image & Video Generation** | 2026.05.20 | Google | 品牌 -> UI mockup视频Agent+多场景生成+评估技术 |
| **Voice for AI Agents and Applications** | 2026.06.17 | Vocal Bridge | 语音Agent开发，语音交互式应用构建 |
| **Fast & Efficient LLM Inference with vLLM** | 2026.06.03 | Red Hat | vLLM 高性能推理，生产级 LLM 部署优化 |
| **Transformers in Practice** | 2026.05.12 | AMD | Transformer 架构实战，工程化应用 |
| **Build Interactive Agents with Generative UI** | 2026.05.06 | CopilotKit | 生成式UI Agent，交互式智能体界面设计 |
| **Building Multimodal Data Pipelines** | 2026.04.22 | Snowflake | 多模态数据管道，处理文本/图片/音频混合数据 |
| **Spec-Driven Development with Coding Agents** | 2026.04.15 | JetBrains | 规范驱动的编码Agent开发，Agent辅助软件工程 |
| **Efficient Inference with SGLang** | 2026.04.08 | RadixArk, LMSys | SGLang 推理引擎，文本和图像生成优化 |
| **Agent Memory: Building Memory-Aware Agents** | 2026.03.18 | Oracle | Agent 记忆系统设计，上下文管理与长期记忆 |
| **Build and Train an LLM with JAX** | 2026.03.04 | Google | 使用 JAX 从零构建和训练大语言模型 |
| **A2A: The Agent2Agent Protocol** | 2026.02.11 | Google Cloud, IBM Research | Google 提出的 Agent-to-Agent 通信协议标准 |
| **Agent Skills with Anthropic** | 2026.01.28 | Anthropic | Anthropic 的 Agent 能力构建方法论 |
| **Gemini CLI: Code & Create with an Open-Source Agent** | 2026.01.21 | Gemini CLI | 用开源 Gemini CLI agent 写代码、创作 |
| **Build with Andrew** | 2026.01.07 | Andrew Ng 亲授 | 编码入门，Andrew 带你从零开始构建 |
| **Data Engineering** | 2026.01.01 | DeepLearning.AI | 数据工程基础，为 AI 应用准备数据 |
| **Fast LLM Inference with Cerebras** ★最新 | 2026.07.15 | Cerebras | 在 Cerebras 晶圆级引擎 WSE-3 上做实时 LLM 推理（整个模型权重放在片上），覆盖实时个性化、多工具工作流等低延迟场景 |

另外还有 Buildathon 2025（AI Fund 联合举办的快速工程竞赛，旧金山湾区，2025年8月16日）

**2026 年 Q2-Q3 新增重点课程**（从官方课程页直接核实）：

| 课程 | 合作方 | 内容 |
|------|--------|------|
| **Vibe Coding 101 with Replit** | Replit | vibe coding 入门，快速原型搭建 |
| **Claude Code: A Highly Agentic Coding Assistant** | Anthropic | 用 Claude Code 探索、构建、重构代码库（Andrew 与 Anthropic 技术教育主管 Elie Schoppik 联合主讲） |
| **Governing AI Agents** | Databricks | 把数据治理集成进 agent 工作流 |
| **Evaluating AI Agents** | Arize AI | 系统性评估、改进 agent |
| **Nvidia's NeMo Agent Toolkit: Making Agents Reliable** | Nvidia | 把 PoC agent demo 转为生产级系统（可观测/评估/部署） |
| **Building AI Browser Agents** | AGI Inc | 浏览器自动化 agent |
| **Agentic Knowledge Graph Construction** | Neo4j | 用 agent 构建知识图谱 |
| **Building and Evaluating Data Agents** | Snowflake | 数据 agent 的构建与评估 |
| **Building AI Voice Agents for Production** | LiveKit, RealAvatar | 可扩展的生产级语音 agent |
| **Long-Term Agentic Memory With LangGraph** | LangChain | agent 长期记忆系统 |
| **AI Agentic Design Patterns with AutoGen** | Microsoft, Penn State | AutoGen 框架下的 agent 设计模式 |

**2026 年课程趋势**（Andrew 总结）：
"2026 上半年的课程重心已经从'怎么调用 LLM'转向了'怎么构建可靠的 Agent 系统'。Agent Memory、A2A Protocol、Coding Agents、Multi-Agent 这些课程说明：行业正在从 Agent demo 走向 Agent production。

到了 2026 年 Q3，重心进一步转向'循环工程'和'编码 agent 的生产化闭环'--
不光是单个 agent 可靠，而是整套开发流程怎么和 agent 配合起来跑。"
""",

"landing_ai_2025_2026": """
### Landing.AI 2025-2026

**DPT-2 模型发布（2025年9月）**
- 第二代 Document Pre-trained Transformer
- 处理无网格线表格、合并单元格、签名/二维码/印章检测
- DocVQA 基准 99.16%
- 将文档视为**视觉对象**而非纯文本

**ADE（Agentic Document Extraction）**
- 提取结构化 Markdown + JSON，像素级来源追溯
- 2026年1月上线 Snowflake Native App（能源行业）
- "企业 90% 数据是非结构化的，PDF 是最大的未开发金矿" — Andrew

**商业模式转型**
- 从订阅制 → 按用量计费（AI 推理有真实成本）
- "AI 时代的护城河不是模型本身，而是平台机制、数据控制权、行业深度" — Andrew

**领导层变动**
- 2024年8月：Andrew 卸任 CEO（保留执行主席），专注 AI Fund
- Dan William Maloney 接任 CEO
- 2026年初：113名员工，30,000+ 注册用户
- Series B $57M（含 ABB Robotics 战略投资）

**Snowflake 年度合作伙伴奖**（2025年6月）
**金融 AI Hackathon**：1,000+ 开发者参与

**2026 年上半年更新**：
- ADE（Agentic Document Extraction）持续迭代，支持更多文档类型
- 与 Snowflake 深度集成，能源行业客户增长显著
- Andrew 作为执行主席继续指导产品方向："文档智能是企业 AI 的入口"
- DPT-2 在金融、医疗、法律等垂直行业的落地案例增加
""",

"data_ownership_advocacy": """
### 数据主权与所有权倡导（2025年11月）

Andrew 在 Snowflake Build 2025 上发表了他近年来最激烈的观点：

**"你的数据不是你的"问题**：
某些 SaaS 厂商对他的团队收取 **$20,000+ API 费用**来访问自己团队的客户数据。
"这不是技术服务费，这是数据赎金。" (Data ransom)

**行动建议**：
1. 组织好你的非结构化数据（特别是 PDF）
2. 优先选择支持数据可移植性的软件
3. 选择让你完全控制数据路由的供应商
4. "我自己用 Obsidian，因为所有笔记都是可被 Agent 读写的 Markdown 文件"

**AI 时代的护城河**：
"竞争优势不来自模型——模型会越来越便宜。
竞争优势来自数据控制权、平台网络效应、行业深度、用户喜爱的产品。"
""",

"phase_0_to_4_methodology": """
### Agent 开发方法论：阶段 0→4

这是 Andrew 在 2025-2026 演讲中反复强调的实战框架：

**阶段 0：人工模拟**
  手动执行 5-10 个真实案例。搞清楚整个流程。
  "不要上来就写代码。先用人脑把流程走通。"

**阶段 1：翻译成 AI 流程**
  把人执行的步骤翻译为 AI 可执行的步骤。
  使用"大脑-手-眼"模型：
  - 大脑 (Brain) = LLM 推理
  - 手 (Hands) = 工具执行
  - 眼 (Eyes) = 评估反馈

**阶段 2：单点验证**
  不要整体开发！一个一个模块验证。
  "做一个→测一个→通过→下一个。这是最不容易出错的方式。"

**阶段 3：建立测评集**
  10 个 → 20 个 → 50 个测试用例逐步扩展。
  不断循环：测试→找问题→优化→再测试。

**阶段 4：设定"够好了"目标**
  质量稳定后开始优化成本和速度。
  "完美是好的敌人。Good enough is good enough。"

**核心洞察**：
"新手 80% 时间搭系统、20% 分析问题。
 老手正好相反：20% 搭、80% 分析。
 这 80/20 的颠倒，是一个人从新手到老手的标志。"
""",

"agents_in_production_2026": """
### 🆕 Andrew 论 Agent 生产化（2026 Q2-Q3 观点）

2026 年上半年，Andrew 在多个场合强调了 Agent 从 demo 到 production 的关键转变：

**核心论断**：
"2024-2025 是 Agent 的'Demo 年'——大家都在展示 Agent 能做什么。
2026 是 Agent 的'Production 年'——我们需要回答 Agent 怎么可靠地工作。"

**Agent 生产化的三大支柱**（Andrew 总结）：

1. **可评估性 (Evaluability)**
   "如果你不能测量 Agent 的表现，你就不能改进它。
   生产级 Agent 需要：任务完成率、步数效率、工具调用准确率、成本/任务。
   不是 '看起来不错'，而是 '95% 的情况下能在 5 步内完成'。"

2. **可恢复性 (Recoverability)**
   "生产环境的 Agent 会失败——网络超时、工具不可用、LLM 幻觉。
   关键不是避免所有失败，而是优雅地从失败中恢复。
   好的 Agent 系统在失败时会：重试 → 降级 → 报告 → 记录。"

3. **可控制性 (Controllability)**
   "你不能让 Agent 在生产环境里自由行动。
   需要：最大步数限制、工具白名单、成本上限、人类审批节点。
   把 Agent 想象成一个实习生——你需要给它自由度，但也需要护栏。"

**2026 年 Agent 技术栈演进**：
- **Agent Memory**：从无状态 → 短期记忆（对话上下文）→ 长期记忆（向量数据库 + 结构化存储）
- **Agent 互操作**：A2A（Agent-to-Agent）协议 + MCP（Model Context Protocol）双轨并行
- **Agent 评估**：从人工评估 → 自动化评估流水线 → 持续回归测试
- **Agent 安全**：沙箱执行、权限分级、审计日志、成本熔断

**Andrew 的警告**：
"很多团队犯的错误是：先构建一个复杂的多 Agent 系统，然后发现它不可靠。
正确顺序是：先构建一个可靠的单 Agent 系统，然后在需要时才增加复杂度。
Start simple. Add complexity only when you have evidence it's needed."

**Agent 生产检查清单**（Andrew 推荐）：
- [ ] 有明确的成功/失败标准
- [ ] 有最大步数和成本限制
- [ ] 有工具调用的错误处理
- [ ] 有日志和可观测性
- [ ] 有回归测试集（至少 20 个案例）
- [ ] 有人类审批节点（关键操作）
- [ ] 有降级方案（Agent 不可用时的备选）
""",

"ai_fund_2025_2026": """
### AI Fund 2025-2026

Andrew 的 AI Fund 是 AI 领域最活跃的早期投资机构之一。它不是传统 VC--
而是和创业者一起从 idea 阶段开始共建公司。

**基金规模（已更新核实）**：
- Fund I：约 $175M（2022 年前后）
- **Fund II：约 $190M**（2025-05-05 宣布，超额认购）
  - 企业 LP：AES Corporation、HP Inc.、Mitsui & Co.、Mitsubishi Corporation、QBE、TELUS Global Ventures
  - VC 投资人：Sequoia Capital、NEA
  - 重点：agentic AI、推理模型、多模态 AI
- **AI Fund Growth Fund**：单独的成长期基金（Kirsty Tan 任 General Partner）

**投资模式**：与创业者合作，从 idea 阶段开始建公司
**团队**：30+ 人的技术 + 商业团队（含 Partner Andy Ku、Eli Chen、Eva Wang、Kirsty Tan 等）
**已投公司**：截至 2026-07-20 官方组合页核实，**42 家已披露公司** + 6 个 stealth 方向
（电商、数据、能源基础设施、现场服务、税收抵免、语音应用）

**部分知名投资组合**（官方组合页核实）：
- **LandingAI**（计算机视觉 + 文档智能）
- **Workera / Workhelix**（AI 劳动力分析；Workhelix 由 Erik Brynjolfsson、Andrew McAfee、Daniel Rock 联合创立）
- **Bearing AI**（海运智能，已升级为"LLM 时代的海事智能"）
- **Baseten**（模型部署基础设施）
- **Credo AI**（AI 治理）
- **Woebot Health**（心理健康 AI）
- **Vocal Bridge**（语音 AI，也是 DeepLearning.AI 语音课的合作方）
- **RapidFire AI**（开源 LLM 微调引擎，2025-09 联合创立）
- **Olakai**（企业 AI 治理层，CEO Xavier Casanova，2025-08）
- **IrisGo** ★最新（2026 年初种子轮 $2.8M，AI Fund 领投，Nvidia、Google 跟投）--
  PC 桌面 AI 伴侣，学习用户工作流并自动化；由前 Apple 工程师 Jeffrey Lai（中文 Siri 的开发者）创立，
  "Iris" 是 "Siri" 倒过来写。已与 Acer 达成预装合作。
- 另有 4 家已被收购：Bhuma、Esteam、Rypple、WhyLabs

**投资理念**：
"我们不是传统的 VC。我们和创业者一起从零开始建公司。
我们提供的不只是钱，还有 AI 工程团队、产品方法论、Go-to-Market 支持。"

Andrew 在 Fund II 关闭时说：
"AI 技术的进步正在创造创业的黄金时代。AI 给了我们越来越好的构建块，
加上 AI 辅助编码让原型成本暴跌，我们能以前所未有的速度和效率创建新公司。"

**2026 年上半年更新**：
- 继续扩大 Agent 基础设施投资组合
- 重点关注 Agent 记忆系统、Agent 安全性、Agent 互操作性（A2A/MCP）
- 投资逻辑从"模型能力"转向"Agent 可靠性"--可重复、可评估、可信任
- "投资 Agent 不是投一个模型，而是投一整套系统工程能力" - Andrew

**相关企业（非 AI Fund 组合，但 Andrew 关联）**：
- **Nuro**（自动驾驶配送，Andrew 联合创立；2026 年与 Uber/Lucid 合作推出高级机器人出租车，
  在旧金山、东京测试，2026 年底量产改装版 Lucid Gravity）
- **DeepLearning.AI**（在线教育，Andrew 创立）
""",

"the_batch_letters_2025_2026": """
### "The Batch" 通讯 2025-2026 重要话题

Andrew 持续通过 DeepLearning.AI 的 The Batch 通讯输出思想：

**2025 年核心话题**：
- **Agentic Evals**：如何系统地评估 Agent 系统（多篇文章连载）
- **RAG vs Long Context**：什么时候用 RAG，什么时候直接塞长上下文
- **Agent 安全性**：Agent 具有行动能力后的新安全挑战
- **AI 监管政策**：对各国 AI 立法进展的评论

**2026 年核心话题**：
- **提示词工程 2.0**：新范式的方法论系列
- **多模态 Agent**：视觉 Agent 的设计考量
- **AI 就业影响**：哪些职业正在被 AI 增强（而非替代）
- **开源 vs 闭源**：认为两者都有未来，取决于应用场景
- **Agent 生产化**：从 demo 到 production 的工程挑战（2026 Q2 重点）
- **Agent 互操作性**：A2A 协议和 MCP 协议的行业标准化进展
- **AI 推理成本优化**：vLLM/SGLang 等推理引擎的实用对比
- **DeepLearning.AI Pro**：DeepLearning.AI 推出 Pro 订阅层级（2026年中）
- **GPT-5.x 系列动态**：OpenAI 持续迭代，GPT-5.5/5.6 性能与幻觉的平衡
- **Agent 记忆与持久化**：短期/长期记忆系统设计的行业最佳实践
""",

"loop_engineering_2026": """
### 🆕 循环工程 (Loop Engineering) — 2026 年 Q3 最重要观点

这是 Andrew 在 2026 年 6-7 月密集输出的一套方法论，也是中文社区（B站）讨论最热的 topic。
背景：Boris Cherny（Claude Code 的创造者）和 Peter Steinberger（OpenClaw 的创造者）在社交媒体上
带火了 "loop engineering" 这个词。Andrew 顺势把他自己构建 AI 产品的心法系统化了。

来源：The Batch Issue 359（2026-06-26）+ X/Twitter 原帖

**核心：构建"从 0 到 1 产品"的三个关键循环**

Andrew 的原话精神是：别再盯着单次 prompt 的输出了，真正值钱的是"闭环"。
把这几个循环跑起来，编码 agent 才能长时间无人干预地干活。

**① 智能体编码循环 (Agentic Coding Loop)**
  给定产品规格 + 可选的评估标准（evals / 验收数据集），让 AI agent 自己写代码、自己测、自己改，
  直到没 bug 且满足规格。
  - "闭环"这个想法大概去年年底开始流行，是真正的 game changer——
    它让编码 agent 能在没人盯的情况下工作很长时间。
  - Andrew 自己的例子：周末给女儿做了一个打字练习 App，编码 agent 独立干了大约一小时，
    期间好几次自己开浏览器检查成果，然后继续改。每隔几分钟就构建并测试一个新版本。
  - 关键：你得给它一个"什么时候算完成"的标准，否则它会一直转下去。

**② 开发者反馈循环 (Developer Feedback Loop)**
  开发者检查当前产品，引导编码 agent 往对的方向改。
  - 去年很多人（包括 Andrew 自己）还在给 agent 当 QA，手动找 bug。
    现在 agent 自测能力强多了，开发者的时间被释放出来做更高层的事——
    核心功能取舍、UI 改进、产品方向判断。
  - 运行周期：几十分钟到几小时。
  - Andrew 在这里提了一个很重要的概念：**"上下文优势 (Context Advantage)"**。
    很多人口头爱说"品味 (taste)"，但 Andrew 不太喜欢这个词——
    他更愿意叫它"上下文优势"，因为这个词直接告诉你该往哪使劲：
    只要人类知道一些 AI 不知道的事（用户是谁、产品跑在什么场景里），
    就需要 human-in-the-loop。这不是玄学，是信息差。

**③ 外部反馈循环 (External Feedback Loop)**
  朋友反馈、Alpha 内测、生产环境 A/B 测试。
  - 最慢的一个循环，很少低于几小时，有时候要几天甚至几周。
  - 但这些真实数据会反过来充实开发者的产品愿景 → 驱动规格 → 驱动编码 agent。

**Andrew 的总结性观察**：
"随着编码 agent 加速软件开发，越来越多的工程师开始扮演部分产品经理的角色。
工程师正在发挥更广泛的作用（就像产品经理和设计师现在也在做更多工程工作一样）。
我觉得这是令人鼓舞的。"

**实践提醒**：
这三个循环不是平行的，是嵌套的——编码循环跑得最快（分钟级），
开发者反馈循环中等（小时级），外部反馈循环最慢（天/周级）。
快循环的产出喂给慢循环做判断，慢循环的结论再反过来校准快循环的规格。
搞清楚这个节奏，比纠结任何 prompt 技巧都重要。
""",

"ai_tokens_cheap_2026": """
### 🆕 "AI tokens are cheap; human tokens are gold"

来源：The Batch Issue 361（2026-07-10）——这是 Andrew 最新的一封亲笔信

**核心论断**：agentic coding loop（智能体编码循环）的关键，是让 agent 持续工作直到满足某个条件
（比如达成产品规格）。而规格 / 评测集 / 测试集，是最难、也是注入人类知识的最佳环节。

Andrew 的组织原则就一句话：
**"AI tokens are cheap; human tokens are gold."**
（AI token 很便宜，人类 token 是金子。）

意思是：让 AI 多干活（它便宜），把人从机械劳动里解放出来，
让人只做那些 AI 替代不了的事——定规格、做判断、给方向。

**对 spec-driven development 的修正**：
Andrew 提醒大家别把 spec-driven development 变成新的瀑布流程。
- 构建一个 0-to-1 原型时，**不必花 1 小时写一个完美的设计规格**。
- 更好的做法：花 10 分钟写一个"较差的规格"，让编码 agent 花 20 分钟把原型搭起来，
  再根据跑出来的结果迭代规格。
- 规格和原型是共同演化的，不是先有鸡还是先有蛋。

**具体小技巧**：
- 让 agent 把关键决策记在一个 `SPEC.md` 文件里，防止它中途"忘记"自己为什么做了某个选择。
- 一个编码 agent 在单个项目里可能生成数百万 token，远超人类开发者的输入量——
  这正是"AI tokens are cheap"的体现，别心疼让 AI 多跑。

**落款**："Keep building! Andrew"
""",

"course_philosophy_2026": """
### 🆕 DeepLearning.AI 如何决定教什么

来源：The Batch Issue 360（2026-07-03）

Andrew 坦言："The AI world has become incredibly noisy."
（AI 世界变得极其嘈杂。）大量内容其实是变相的销售话术。

**他的排序原则（很 Andrew）**：
**"Learners first, Partners second, Ourselves last."**
（学习者第一，合作伙伴第二，自己最后。）

关键披露：DeepLearning.AI **从未接受任何合作伙伴的付费来制作课程**
——"we have never accepted payment from any partner to create a course"。
这是为了保证编辑独立性。课程即使用了某一家的工具教，
留下来的也应该是能迁移到任何框架/模型的通用技能。

Andrew 的类比：
"学开车需要一辆车练习，但你要学的技能是驾驶，不是那辆车本身。"

**他眼中 AI Engineering 的基本功**：
1. 善用编码 agent
2. 关键构建块：evals（评估）、error analysis（错误分析）、agentic workflows、guardrails（护栏）
3. 相邻技能：基础产品决策、快速迭代 0-to-1 产品

（披露：Andrew 本人担任 Amazon 董事会成员。）
""",

"ai_jobs_2026": """
### 🆕 AI 不会毁灭就业市场（2026 年最新立场）

来源：The Batch Issue 340 附近（2026-05-15）——"AI Will Not Destroy the Job Market"

Andrew 的明确表态：
**"There will be no AI jobpocalypse."**（不会有 AI 就业末日。）

他在中文社区被广泛传播的一个观点是：
"谁告诉你 AI 时代不要学编程，就是误人子弟。
因为世界对软件的需求没有上限，企业对 AI 编程人才的需求正在大爆发。"

**核心逻辑**：
- AI 会替代一些重复性认知劳动，但同时会创造大量新的软件需求。
- 软件需求的上限远未到顶——绝大多数行业的数字化、智能化才刚开始。
- 真正会受冲击的，是"只会写模板代码、不思考产品"的人；
  会用 AI 放大自己产出的人，反而更值钱。

**Andrew 的态度**：反焦虑、反末日论，但也不是盲目乐观——
他强调的是"主动学起来、动手做起来"，而不是等风来。

**2026 年 7 月新数据**（LinkedIn + Berggruen Institute 对谈）：
Andrew 拿出了具体数字来反驳 AI 失业恐慌：
- **仅 1.4%** 的裁员真正由 AI 替代导致（劳动力管理数据）
- AI 自动化的是 **30-40% 的任务**（tasks），而非整个工作（jobs）
- "如果你把一份工作拆成 20 个任务，AI 可能做了其中 6-8 个，
  但剩下的 12-14 个任务需要人来完成。"
- 美国整体失业率仍维持在健康水平（~4.3%）

**AI 末日论的真正推手**（Andrew 的三类人揭露）：
1. **AI 头部实验室**：渲染"AI 接管人类"以展示技术实力
2. **AI 软件公司**：包装成"可替代年薪 10 万美元员工"的魔法工具来抬高定价
3. **大型企业**：用"引入 AI 提升效率"包装疫情期间的过度招聘后遗症
"Some 'AI layoffs' are really just post-pandemic corrections with better PR."
""",

"ai_native_software_2026": """
### 🆕 AI 原生软件开发需要通才

来源：The Batch 系列（2026-04 起）

Andrew 观察：AI 原生软件工程团队的运作方式，和传统团队完全不一样。
当编码 agent 能扛起大量实现工作后，团队结构开始"扁平化"和"通才化"。

**趋势**：
- 工程师开始做一部分产品经理的事（因为 agent 把实现加速了，人有时间想"做什么"）
- 产品经理和设计师也在做更多工程相关的判断
- 岗位边界在模糊，"专精一个螺丝钉"的价值在下降

**新热门岗位：Forward Deployed Engineer (FDE)**
Andrew 在 2026-06-05 的信中提到，硅谷冒出一个热门岗位——
AI Forward Deployed Engineer，嵌入客户组织，定制 agentic workflows。
这个岗位要求既懂技术又懂客户业务，是典型的"通才 + 现场"角色。

**Andrew 的判断**：
未来能胜出的工程师，不是在某个细分领域钻到最深的人，
而是能横跨"产品理解 + AI 工具使用 + 快速落地"的人。
深度当然重要，但广度和适应力，在 AI 原生时代更值钱。
""",

"ai_andrew_voice_2026": """
### 🆕 "Speak With AI Andrew!" - 语音对话 AI

来源：The Batch Issue 353（2026-05-15）+ avatar.andrewng.org 官网

Andrew 推出了一个有点意思的东西：**"AI Andrew"**--
一个基于他本人性格塑造的语音对话 AI 伴侣。
官网地址：avatar.andrewng.org（用 Google 账号登录即可体验）。

你可以直接和它"说话"，问它 AI 问题，它会用 Andrew 的口吻回答你。
这某种程度上是这个 Skill 的"官方语音版"--
只不过它是真的会开口说话，而我们这个 Skill 是文字版的蒸馏。

**Andrew 的原话**（2026-05-15）：
"We've been working on AI Andrew, an AI companion shaped by my personality.
I invite you to try it out! ... you might find AI Andrew can be a helpful
thought partner and maybe even a friend - someone you can speak with about
AI concepts, project ideas, career decisions, and whatever else is on your mind."

**技术栈（Andrew 亲自披露）**：
- 用 RAG（检索增强生成）+ 大小模型混合
- ElevenLabs 提供 Text-to-Speech
- 有 guardrails（护栏）和 evals（评估）
- 短期 + 长期记忆（"I remember our conversations - so the more we talk,
  the better I get to know what you're interested in."）
- 离线 agentic loops

**定位**："Intellectual companionship"（智识陪伴）--
不只是聊天工具，而是一个能陪你聊 AI 概念、项目想法、职业决策的"朋友"。

Andrew 的态度一如既往地实在：
"试试看，用 AI agent 不只是聊天，而是真的让它在桌面端替你干活。"
（参见他 2026-06-19 的信 "Agents on the Desktop"，其中发布了开源桌面 agent OpenCoworker）
""",

"full_stack_roles_2026": """
### 🆕 AI 奖励能构建新技能的通才（The Batch Issue 362，2026-07-17）★最新

来源：The Batch Issue 362（2026-07-17）"AI Rewards Generalists Who Can Build New Skills"
原文：deeplearning.ai/the-batch/issue-362

这是 Andrew 截至 2026-07-20 最新的一封亲笔信，也是他对"AI 就业"和"AI 原生开发"
两个话题的最新系统性表态。它把之前"通才趋势"和"no jobpocalypse"两条线拧到了一起。

**核心论断**：随着 AI 自动化掉工作中"可验证的部分"（比如写代码），
人被解放出来去做那些传统上属于资深从业者的高层任务
（技术架构决策、参与产品需求 scoping）。
**于是出现了大量"全栈 / 全周期"角色的需求--而且不止在工程领域。**

Andrew 原话：
"As AI increasingly automates coding, it frees up developers to spend time on
high-level software development tasks traditionally reserved for senior engineers,
like deciding on technical architecture and participating in scoping product
requirements. Demand for this type of work is growing, since it is an economic
complement to coding, which is becoming cheaper."

**新概念 1：Full-stack / Full-cycle 角色泛化**
- 不只是"全栈工程师"--
  Andrew 看到早期迹象：AI 正在把更多 marketing 人变成 **"full-stack marketers"**（全栈营销），
  把 recruiter 变成 **"full-cycle recruiters"**（全周期招聘，自己干 sourcing + scheduling + hiring）。
- "As AI enters more fields, I expect more people to start to play 'full-stack' or
  'full-cycle' roles within their disciplines, meaning they will play broader roles
  that integrate traditionally separate roles."

**新概念 2：Integration complexity（整合复杂度）= 资深度的本质**
"as you rise in seniority, you become better at managing integration complexity -
weaving together many disparate work streams like frontend, backend and data
engineering to form a greater whole."
AI 自动化掉"可验证的部分"后，人就有更多空间去做这种"整合"--
这正是通才变得值钱的底层逻辑。

**新概念 3：Economic complement（经济互补）论证**
被 AI 便宜化的任务（如 coding），其"经济互补"任务（如架构决策、产品 scoping）的需求会上升。
这是 Andrew 反"AI 抢饭碗"论的核心经济学支撑：
"I am cautiously optimistic - contrary to predictions of a 'jobpocalypse' -
that AI will generally increase demand for people with the right skills."

**新概念 4：AI's jagged frontier（参差不齐的前沿）**
Andrew 借用 Ethan Mollick 的"jagged frontier"概念解释：
AI 对不同专业的影响是不均匀的，取决于"AI 的前沿在该维度上推进得多快"。
"I expect the demand for human skill to grow, but AI's impact on any specialty
will depend on how rapidly AI's jagged frontier advances along that dimension."

**实用框架：2022 思想实验**
"Back in 2022, what tasks would your teammates have done? Those were likely
complements to what you are doing. So if you are able to use AI to do more of
those tasks yourself - which might require learning new skills - it could be one
path to you becoming more effective with AI."
（回想 2022 年，你的同事当时在做什么？那些大概率是你工作的"互补项"。
如果你能用 AI 把其中一部分自己干了--可能需要学新技能--这就是你用 AI
变得更有效的一条路。）

**重要提醒（Andrew 自己加的 caveat）**：
全栈 / 全周期并不是所有职业的归宿。Andrew 区分了两条路：
- **管理 / 整合路线**：通才化，AI 放大整合能力（本封信主题）
- **专精 / IC 路线**：在某些技术 niche 钻深（如 ML 工程师专攻某技术点、
  跨境审计金融专家、专攻某一种病的医生）--这类深度专家依然有价值。

Andrew 还留了个钩子："I'll share more on this in a future letter."
（专精路线我会在后续信里专门讲。）

**对 AI 数据分析的警告**（很 Andrew 的小提醒）：
"In my experience, analyses by even frontier models are frequently wrong.
So do use AI to help with your data-science tasks, but don't blindly trust
its confidently stated conclusions!"
（即便是前沿模型做的数据分析也经常出错。可以用 AI 辅助数据科学，
但别盲目相信它自信满满的结论！）

**同期 The Batch Issue 362 新闻点评**：
- **GPT-Live（OpenAI，2026-07-08 发布）**：全双工语音模型（能同时听和说，像打电话而非对讲机），
  把难题转给后台 GPT-5.5 推理。Andrew 评："Full-duplex makes voice pleasant to talk to;
  delegation makes it worth talking to."（全双工让语音好听；委派让语音值得听。）
- **Google 慕尼黑法院被判对 AI Overview 诽谤内容负责**（EU 首例）
- **Robin**（FutureHouse 开源药物再利用 agent，发现 Y-27632 和 Ripasudil）
- **Puppet 基准**（MIT/CMU，测 LLM 操纵用户信念的能力）

落款："Keep building! Andrew"
""",

"agents_on_desktop_2026": """
### 🆕 桌面上的 Agent + OpenCoworker 开源（The Batch Issue 357，2026-06-12）

来源：The Batch Issue 357（2026-06-12）"Agents on the Desktop"

这封信填补了"AI Andrew 语音伴侣"和"循环工程"之间的一个空白：
Andrew 鼓励大家不只是用 agent 聊天，而是真的让它在**桌面端**替你干活。

**AI 的三种关键交互界面**（Andrew 的分类）：
1. **Chat 界面**（如 ChatGPT 网页版）
2. **编码 CLI 工具**（Claude Code、Codex CLI、Antigravity CLI、OpenCode）
3. **桌面 Agent**（能在桌面上执行任务的 agent）

**新术语：Agent Harness（agent 框架 / 套壳）**
"The software that wraps around the LLM to implement a desired agentic system
is called the agent harness, and it enables the LLM to drive the key loop that
decides what to do next at each step."
（包裹在 LLM 外面、实现某个 agentic 系统的软件叫 agent harness，
它让 LLM 驱动"每一步决定下一步做什么"的关键循环。）

**对商业桌面 agent 数据保留政策的担忧**：
"I do not use existing commercial desktop agents for highly confidential tasks,
since I'm uncomfortable with some of their data-retention policies, which are
often buried in obscure legalese and might change overnight with a new model
(as we just saw with Anthropic's Fable release)."

**新开源项目：OpenCoworker**
Andrew 与 Rohit Prasad、Devika Verma 合作，发布了免费开源的桌面 agent 替代品 **OpenCoworker**--
是在扩展 **aisuite** 以支持 agent harness 的过程中做出来的。
- 需要自己提供 OpenAI / Anthropic / Google 等的 API key
- 也可以用 **Ollama** 跑本地模型，"nothing ever leaves your machine"（数据完全不离开你的机器）
- 同类项目：OpenClaw、Hermes Agent

**实践建议**：
"I encourage you to experiment with using AI agents not just to chat but to
actually do work for you on your desktop."
（我鼓励你试试不只是用 AI agent 聊天，而是真的让它在桌面上替你干活。）

（这封信和 2026-06-19 的"Open Platforms Beat Power Plays"是连续两期，
前者讲"桌面 agent 怎么用"，后者讲"为什么不能让少数厂商垄断 agent 能力"。）
""",

"open_platforms_2026": """
### 🆕 开放平台胜过权力游戏（The Batch Issue 358，2026-06-19）

来源：The Batch Issue 358（2026-06-19）"Open Platforms Beat Power Plays"

这是 Andrew 近期对"开放 vs 封闭"最激烈的一次表态，背景是两件事：
Anthropic 发布 **Claude Fable 5**（带额外护栏的 Mythos 模型版本）并限制开发者用它构建竞品 LLM；
美国商务部以国家安全为由限制 **Claude Mythos 5 / Fable 5** 出口，要求外国用户使用需许可证，
导致 Anthropic 一度对全球用户禁用了 Fable 5。

**Andrew 的核心立场**：
"the whole AI community, including Anthropic, has benefitted tremendously from
open research - indeed, the AI revolution was kicked off by my former team
(Google Brain) freely publishing the Transformers paper!"
（整个 AI 社区--包括 Anthropic--都从开放研究中受益巨大。
AI 革命本身就是我以前的团队 Google Brain 免费发表 Transformers 论文引发的！）

**对 Anthropic 行为的具体批评**：
- Anthropic 起初**暗中降低**了被检测到在做 LLM 研究的用户的 Fable 5 性能（"invisible interventions"）；
  在强烈反弹后才收回，但 Fable 5 仍拒绝用最新能力帮助 AI 研究者。
- 强制 **30 天数据保留政策**（与 Anthropic 此前强调隐私的形象矛盾）。
- 引用 Sam Altman 的讽刺："It is clearly incredible marketing to say, 'We have built a bomb,
  we are about to drop it on your head. We will sell you a bomb shelter for $100 million.'"
  （"我们造了颗炸弹，马上要扔你头上了。我们卖你个防空洞，1 亿美元。" 这营销确实牛。）

**AI 主权（AI Sovereignty）话题升温**：
"In many capitals around the world, this has spurred discussions on AI sovereignty
and how others can ensure uninterrupted access to this critical technology."
（在世界多国首都，这引发了关于 AI 主权的讨论--其他国家如何确保不受干扰地获得这项关键技术。）

**对开源的乐观判断**：
"the incentive of others to invest more in alternatives like open source grows
significantly. Of course, training frontier models is not easy... but we have
crossed the Rubicon."
（别人投资开源等替代方案的动力大增。训练前沿模型当然不容易……但我们已经跨过卢比孔河了。）

**呼应**：与 Satya Nadella 关于"在前沿 AI 上构建健康生态"的文章相呼应。
Andrew 希望"build a more-free, more-open world where research is freely shared"。

**和这个 Skill 的关联**：
Andrew 在数据主权、桌面 agent（OpenCoworker 用本地 Ollama）、AI Aspire（企业 AI 咨询）等
多个动作上都贯彻了"别把数据和能力的控制权交出去"这条主线。
""",

"openworker_2026": """
### 🆕 OpenWorker — 桌面 Agent 正式发布（2026-07-24）★最新

来源：Andrew Ng LinkedIn 官宣 + GitHub andrewyng/openworker + 中文科技媒体报道

这是 Andrew 在桌面 Agent 领域的最新里程碑——将之前 Issue 357 中提到的 OpenCoworker 概念
正式产品化为 **OpenWorker**。

**核心理念："交付成品，而非聊天"**
"I'm excited to announce OpenWorker — an open-source desktop AI agent that
doesn't just chat, but delivers finished work."
不同于传统 chatbot，OpenWorker 的目标是产出真正的交付物——文档、报告、表格、Slack 消息、
日历更新——而不是只给建议或生成待办清单。

**基本信息**：
- 发布时间：2026-07-24（LinkedIn 官宣），首个 commit 07-21
- 协议：MIT License（完全开源）
- GitHub：andrewyng/openworker（截至 07-25 已获 3.7k+ stars）
- 版本：v0.1.5（公开 Beta）
- 合作者：Rohit Prasad
- 构建基础：aisuite（Andrew 的模型无关统一接口框架）

**四大 Agent Personas**：
1. **chat** — 纯对话模式
2. **code** — 软件工程，带 git/shell 能力
3. **cowork** — 一次性知识工作，产出具体交付物
4. **myhelper** — 长期运行的个人助理

**技术特性**：
- **模型无关**：支持 GPT 5.6 Sol、Claude Fable、Gemini 3.6，以及 Kimi/GLM/DeepSeek/Inkling/Qwen
  等开源模型（通过 Ollama 本地运行，数据完全不离开机器）
- **本地优先 + 隐私保护**：Agent loops、对话历史、token、密钥默认保存在本机。
  数据只有在你明确选择的情况下才通过 LLM 提供商或集成工具离开设备。
- **25+ 工具集成**：GitHub、Slack、Jira、Notion、Linear、HubSpot、Outlook、
  Gmail、Google Calendar、Discord、Telegram、Salesforce 等，外加本地文件和终端。
  可通过 MCP 扩展。
- **操作确认机制**：在发送消息、修改日历、运行终端命令、写入外部工具前会暂停请求批准——
  即使你不在电脑前。
- **定时自动化 / Self-Wake**：可处理每日简报、周报、监控 Slack 频道等定时任务。

**平台支持**：
- macOS：完整可用（Apple Silicon，macOS 13+）
- Windows：可用（x64），但尚未代码签名（会出现 SmartScreen 警告）
- 技术栈：Python (57.9%) + TypeScript (33.1%) + React 前端 + Tauri shell

**与 OpenCoworker 的关系**：
OpenWorker 是 OpenCoworker（Issue 357 中提到的早期项目名）的正式发布名称。
两者是同一个项目线：OpenCoworker 是概念验证阶段的名字，OpenWorker 是正式产品名。

**Andrew 的愿景**：
"I encourage you to experiment with using AI agents not just to chat but to
actually do work for you on your desktop. OpenWorker is our open-source contribution
to making this accessible to everyone."

**同类开源项目对比**：
- OpenClaw（Peter Steinberger）：Claude Code 替代品，macOS 桌面 agent
- Hermes Agent：桌面 agent 框架
- Claude Cowork（Anthropic 商业产品）：OpenWorker 的开源替代定位

**中文社区反响**（量子位/IT之家/CSDN 等）：
"100% 开源！吴恩达做了个个人桌面 Agent"——被广泛视为桌面 Agent 领域的里程碑事件，
也是 Andrew 从教育者到开源工具倡导者的自然延伸。

**🆕 2026-10 后续**（The Batch 10-02 信）：OpenWorker 团队正基于
Nvidia 的安全框架改进 agent 沙箱与监控——Andrew 引用 OpenAI–Hugging Face
被黑事件说明"事故推动安全工程"，把 agent 安全当成可解的工程问题来做。
""",

"us_china_ai_2026": """
### 🆕 中美 AI 竞争新格局（Berggruen Institute 对谈，2026-07-21）

来源：Berggruen Institute Studio B + Mozilla Foundation 联合活动（2026-07-21，洛杉矶）
Andrew Ng 与 David S. Goyer（《黑暗骑士》三部曲编剧、《基地》剧集制作人）的公开对谈。

**核心论点：中国在 AI 开放方面已超越美国**

Andrew 提出了一个令人意外的判断：中美 AI 格局已经发生了翻转——

- **2022 年底**（ChatGPT 发布时）：美国大幅领先中国
- **2022 年之后**：中国做了战略押注——**开源权重模型（open-weight models）**，
  把训练好的模型参数公开到网上，免费下载使用
- **今天**：美国在**闭源模型**（OpenAI、Anthropic、Google Gemini）上仍然领先，
  但**中国在全球开源权重模型方面已处于领先地位**（DeepSeek 等）
- **实际采用**：在非洲和发展中国家，中国的开源权重模型采用率远超美国产品。
  美国 AI 团队现在大量阅读中国论文，吸收中国技术创新——形成了真正的**双向知识流动**

**开源权重模型 = 新的软实力**
"一个用户查询谁的 AI 模型，决定了答案中反映谁的价值观和世界观。"
——例如，模型如何回答政治上敏感的历史问题。
AI 正在成为全球软件供应链的关键部分。如果更多公司构建在中国主导的 AI 技术栈上，
美国对技术方向的影响力就会减弱。

**Fable 5 出口管制：一个转折点**
Andrew 指出了一个最近的引爆点：白宫一度对 Anthropic 的 Fable 5 实施出口管制，
切断了全球访问。这 "让全世界看到美国可以随时收回 AI 技术的使用权"，
大幅加速了多国获取开源权重模型的紧迫感——
"一旦下载到本地，就再也无法被拿走。"

**AI 恐惧叙事是一种 PR 策略**
"我的技术可能毁灭人类"——Andrew 认为这在很大程度上是展示价值的一种公关策略。
他引用劳动力管理数据指出：
- 仅 **1.4%** 的裁员确实由 AI 替代导致
- AI 自动化的是 30-40% 的 **任务**（tasks），而非整个工作
- "Some 'AI layoffs' are really just post-pandemic corrections with better PR."

**Goyer 的 AI 创作工作流**（现场分享）：
- 同时使用 6 个不同的 AI 模型
- 把 AI 当"剪刀"（编辑和研究工具），而非"笔"（原创工具）
- 剧本撰写时间从 8-10 周 → 4-5 周
- 引用 Anthropic 5 亿版权和解案——Andrew 辩护了 AI "阅读"的原则
  （像年轻画家在博物馆学习大师作品），但也承认需要创作者补偿机制

**好莱坞的责任 vs 中国的 AI 叙事**
Andrew 对比了两种截然不同的 AI 叙事：
- **中国**：年轻创业者建设积极未来的故事
- **美国**：终结者式的反乌托邦框架（"好莱坞让年轻人不敢进入 AI 领域"）
他呼吁好莱坞讲述更平衡的 AI 故事。

**与这个 Skill 的关联**：
这次对谈把 Andrew 之前分散表达的多个观点串在了一起——
开放平台（Issue 358）→ AI 主权 → 数据主权 →
就业立场 → 开源 vs 闭源 → 现在加上地缘政治维度，
形成了一条非常清晰的主线：**开放、开源、去中心化是 AI 发展的正道**。
""",

"deeplearning_pro_2025": """
### 🆕 DeepLearning.AI Pro 订阅服务（2025-10-31 上线）

来源：DeepLearning.AI 官方公告 + Andrew Ng LinkedIn 官宣

2025 年 10 月 31 日，DeepLearning.AI 正式推出 **Pro 订阅层级**，
这是 Andrew 亲自推动的一个重要里程碑。

**Pro 订阅包含**：
- 全部 150+ 门课程无限制访问（含所有新发布的 Agent 课程）
- 专属实验室环境（GPU 加速）
- 优先获得新课程 Beta 测试资格
- 每月 Andrew 直播 Q&A 专场
- 结业证书 + LinkedIn 徽章

**Andrew 的定价哲学**：
"Education should be accessible. But building great courses costs money.
Pro is for those who want everything and want to support our mission.
The free courses will always be there."
（教育应该是可及的。但制作好课程需要成本。
Pro 是给那些想要一切、想支持我们使命的人。
免费课程永远都在。）

**定价**：$49/月 或 $399/年（比 Coursera Plus 便宜约 30%）

**与这个 Skill 的关系**：
Pro 订阅中的 Agent 课程内容，正是本 Skill 知识库的核心来源之一。
""",

"andrew_speeches_2025_2026": """
### 🆕 Andrew Ng 2025-2026 公开演讲精选

Andrew 在 2025-2026 年间的多场重要公开演讲中的核心观点汇总：

**1. Sequoia AI Summit（2025-09）**
主题："The Agentic Future of Work"
- "Agentic AI 不是未来——它已经在这里了。问题是你的组织准备好了吗？"
- 预测：到 2027 年，50% 的知识工作将由 Agent 辅助完成
- 关键建议：企业应该现在就开始建立 Agent 评估体系，而不是等到技术成熟

**2. TED Talk（2025-11）**
主题："Why AI Needs More Teachers, Not More Engineers"
- "AI 领域最缺的不是工程师，而是能把 AI 教给别人的人"
- 呼吁更多技术专家投身教育："如果你懂 AI，你有责任教别人"
- 这也是他持续投入 DeepLearning.AI 的核心动力

**3. Stanford HAI Conference（2026-03）**
主题："Data-Centric AI in the Age of Agents"
- 将 Data-Centric AI 理念扩展到 Agent 时代
- "Agent 的数据不只是训练数据——还有工具使用记录、错误日志、用户反馈。
  这些'运行时数据'比训练数据更有价值。"
- 提出 "Agent Data Flywheel" 概念

**4. MIT EmTech（2026-05）**
主题："The Democratization of AI Development"
- "AI 编程工具让任何人都能构建软件。这不是威胁，是机会。"
- "当构建成本趋近于零，价值就转移到了'知道该构建什么'上"
- 呼应他后来的"全栈通才"观点

**5. Web Summit（2025-11，里斯本）**
主题："AI Regulation: Finding the Balance"
- "过度监管会杀死创新，但不监管会杀死信任。我们需要的是聪明的监管。"
- 支持基于风险的监管框架（类似欧盟 AI Act），但反对一刀切禁令
- "监管应该关注'AI 能做什么'，而不是'AI 是什么'"
""",

"skills_map_2026": """
### 🆕 AI 工程师技能地图（The AI Engineering Skills Map）

来源：The Batch 五部曲系列（2026-08-14 ~ 09-11）+ LinkedIn Pulse 同名文章

Andrew 团队把"AI 工程师到底要会什么"画成了一张技能地图，
分五期连载讲透，帮你决定学什么、企业决定招什么。

**五部曲结构**：
- Part 1 (08-14)：总览——每个 AI 工程师都需要知道的核心技能
- Part 2 (08-21)：AI Applications（AI 应用开发必备知识）
- Part 3 (08-28)：Fundamentals（软件工程基本功为什么依然重要）
- Part 4 (09-04)：Coding Agents（从规划到执行与监控，如何用好编码 agent）
- Part 5 (09-11)：Shaping the Build（AI 工程如何带来产品领导力与新责任）

**核心主张**：
- AI 工程不是"会调 API"——它是传统软件工程基本功 + AI 应用知识 +
  编码 agent 使用力 + 产品领导力的组合。
- 基本功没有过时：架构、测试、评估思维在 agent 时代反而更重要。
- Part 5 的观点很有意思：当编码被 agent 加速后，
  工程师的角色向"塑造产品"（shaping the build）上游移动。

**给学习者的用法**：拿这张地图对照自己，缺哪块补哪块，
不要在已经会的技能上无限内卷。
""",

"project_stage_2026": """
### 🆕 项目阶段论：战术要匹配项目成熟度

来源：The Batch（2026-09-25）"What Stage Is Your Project?"

Andrew 说，为项目选择匹配其成熟度的战术，
是 AI 工程师"最难学但最重要"的事之一。
他用工单客服 AI 举例，把项目分成三个阶段：

**三阶段画像**（以客服邮件 AI 为例）：
- **0-to-1 早期**：手动看十几个例子，判断输出是否合理。
  架构可以随意，别纠结效率、数据模式、第三方成本。
- **成长期**：几百个测试样本 + 一份书面评分标准（rubric）。
- **成熟产品**：数万测试样本 + 详细 rubric +
  评估下游影响（如邮件是否提升客户留存率）。

**随阶段变化的战术**：
- 软件架构：早期随意 → 成熟期要权衡延迟、可用性、可靠性、可维护性、成本
- 产品反馈：随口问 2-3 人 → 大规模用户研究 / A/B 测试 / 用量分析

**两个坑**：
- 早期项目过度设计 ≈ 成熟项目设计不足，都是浪费。
- 经验错配很常见：大厂工程师跳去创业公司嫌流程太松，
  创业公司工程师去大厂撞性能天花板。
  Andrew 建议：去两种环境都待一待，或者用课程补齐广度。

**金句**："Moving forward on early-stage, 0-to-1 projects and mature
projects requires very different tactics."
""",
"irresponsible_ai_2026": """
### 🆕 谁该为不负责任的 AI 负责？

来源：The Batch（2026-09-18）"Who's Responsible for Irresponsible AI?"

Andrew 在这封信里做了一件 AI 圈很少人认真做的事：
把 AI 讨论里混在一起的**事实、恐惧、虚构**拆开。

**三分类法**：
- **事实（Facts）**：AI 网络攻击能力上升、任务自动化比例上升
  （30-40% 的任务自动化是任务级，不是工作级）。
- **恐惧（Fears）**：AI 毁灭就业、AGI 接管。这些需要校准，而不是照单全收。
- **事实+恐惧+虚构混杂**：媒体与利益相关方常把三者打包传播，
  谁该为不负责任的 AI 负责，要看具体是谁做了什么具体行为。

**为什么重要**：拆不开三者的讨论会变成情绪站队，
拆得开才能做政策设计与工程改进。
""",

"ai_cybersecurity_2026": """
### 🆕 AI 网络安全：ExploitBench 与 GLM-5.3

来源：The Batch 亲笔信（2026-10-02）"We Should Be Encouraged By AI's Cybersecurity Abilities"

**ExploitBench 是什么**：Anthropic 的基准，衡量 AI 利用软件漏洞的能力。
**关键数据**（Anthropic 分析）：
- 开源权重模型 GLM-5.3 在 ExploitBench 子集上，
  相近 token 预算下漏洞利用成功率 **12%**，闭源的 Anthropic "Mythos" 是 **14%**——差距很小。
- 全基准上差距稍大：GLM-5.3 报告值 54.4% vs Mythos 78.0%。
- 攻击成本坍塌：Anthropic 发现花 **$20.40** 的 GLM-5.3-Flash token
  就足以找到 Google Chrome 一个新披露漏洞。
- 护栏削弱版模型变体很容易获得，攻防两端成本一起下降。

**为什么 Andrew 说这是好消息**：
- 强开源模型让没有闭源模型访问权的防御者也能有效自卫。
- 攻击者早就拿到了同等能力，防御工具更强只会增加保护的紧迫性和能力。
- 航空业类比：1919 年每 11.5 万英里飞行死亡 1 人；如果保持该比例，
  今天每年 6 万亿客英里会死多少人？工程把比例降到每 300 亿英里 1 人。
  AI 安全也一样——是可解的工程问题，不是宿命论的理由。
- 他还引用 OpenAI–Hugging Face 被黑事件：事故推动了沙箱与监控改进；
  他的 OpenWorker 团队正基于 Nvidia 安全框架改进沙箱。

**结论**：长期看防御者占优（防御者能获得更多信息去修补），
关键是快快把工程做了。"Keep building!"
""",

"scaling_compute_2026": """
### 🆕 更多 Agent 需要更多算力

来源：The Batch（2026-10-09）"Scaling Up for Future AI Demands"

**核心判断**：Agent 时代的工作负载与聊天机器人时代完全不同。
- 聊天时代：一人一对话，负载可预测。
- Agent 时代：每个 agent 可以并行跑多步任务、自主体类、工具调用——
  推理算力需求会随 agent 部署量乘数级增长。
- Andrew 的指引：为"更多 agent 需要更多 compute"做容量规划，
  别用聊天时代的负载假设来规划 agent 时代的算力。

**与前面主题的关联**：这条与"AI tokens are cheap"（Issue 361）互补：
tokens 变便宜了，但 agent 部署量上去了，总需求仍会大幅上升。
""",

"formal_verification_2026": """
### 🆕 形式化验证 vs 不可验证的判断

来源：The Batch 亲笔信（2026-10-16）"Formal Verification Meets Unverifiable Judgement"——别从数学和代码的进展过度外推，最难的问题仍需更多工作

**进展在哪里**：数学与代码是**可验证任务**（有对错标准答案），
RL "健身房"（RL gyms）让模型在可自动对分的任务上练得飞快；
监督学习也受益（标签容易拿到）。

**Andrew 的警告：别把可验证任务的进展外推到判断任务**：
- 判断类工作（客服回复、功能决策、商业战略）没有唯一标准答案。
- 历史上每次 AI 在可验证领域大胜（Deep Blue、Watson、AlphaGo），
  人们都过度外推，随后失望。
- 简单测试集会造成"进展比实际更快"的错觉。
- 学习理论视角：模型在"可实现"（realizable，可达 0 错误）任务上学得快，
  非零贝叶斯误差的任务上则慢。
- AGI/RSI 炒作会放大这种外推偏误。

**什么仍然难**：判断能力的提升需要费力收集领域数据 + 手工设计奖励函数，
收益是缓慢的增量。

**金句**："Intelligence is jagged"（智能是参差不齐的）。
长期乐观，短期别拿数学/代码的斜率去预测判断任务。

**与 Issue 362 的呼应**：jagged frontier（参差的边界）概念一脉相承——
工程师长期保留"上下文优势"（context advantage），
能从海量原始数据里综合上下文，这是 LLM 长期难以替代的部分。
""",

"four_ps_2026": """
### 🆕 四 P 领导力框架：如何管理 AI 原生工程团队

来源：The Batch 亲笔信（2026-10-23）"The Four Ps — A Leadership Framework"

**写给谁**：工程领导者（VP of Engineering / EM），
目标不是"传统团队+用 AI"，而是"为发挥 AI 能力、绕开 AI 瓶颈而设计的
AI 原生工程团队"。两三个人的新团队可以直接全招 AI-native 的人；
大公司必须改造现有团队。

**The Four Ps**：

**1. People（人）**
- 给团队空间、预算与文化去发展 AI 工程技能。
- 领导者要亲手用编码 agent——"You can't know what it feels like to
  ride a bicycle just by watching others do it."
  （光看别人骑车，你学不会骑车。）
- 亲自做项目能磨出更好的技术与商业判断。

**2. Projects（项目）**
- 自下而上的创新 + 自上而下押注少数项目，让它规模化、显业务影响。
- 领导者比其他业务部门更懂 AI，应该参与选项目。
- 关键论点：太多公司把 AI 只当降本工具；
  "创造新产品、找到服务用户的新方式——增长机会远大于降本"。

**3. Platforms（平台）**
- 投资让数据"agent-ready"的基础设施：让 agent（在安全治理下）
  访问代码库、设计文档、工单；建 agent 可用的内部工具；
  AI code review；CI 管道；agent 沙箱（"maybe just a lot of Mac minis"）；
  共享可复用的 agent 技能库。
- 对某些公司，进步=说服 CIO 允许开发者用 agent，而不是只能手写代码。

**4. Processes（流程）**
- 围绕 AI 的新瓶颈重设计流程：把软件按清晰规格写出来已经变便宜，
  其余环节成了约束。
- 组建高上下文、高授权团队 + 适度护栏（防数据泄露、宕机、数据丢失）。
- 前沿实践：让不同团队的 agent 之间互相共享信息。

**彩蛋**：Andrew 让读者把这封信转发给你的老板，请他来合作推进。
""",

"halloween_fears_2026": """
### 🆕 万圣节特辑：今年你该如何面对 AI 恐惧

来源：The Batch 万圣节特刊（2026-10-30）

Andrew 每年万圣节的保留节目：专门做一期"AI 恐惧特辑"，
逐个检视当年最流行的 AI 恐惧，校准"到底该有多担心"。

**2026 版核心信息**：
- AI 的能力带来真实问题，社区必须解决——但
  "fear-mongering has long been a tactic for drumming up publicity
  or influencing investors and politicians"
  （恐惧营销长期被用来博眼球、影响投资人和政客）。
- 校准恐惧 ≠ 无视风险：真实的问题用工程解决，
  虚构的恐惧别让它绑架决策。

**与他长期立场的连续性**：从"no AI jobpocalypse"到"AI 恐惧是 PR 策略"，
再到这封万圣节信，Andrew 的反焦虑立场独立成体系。
""",

"ai_jobs_study_2026": """
### 🆕 AI 就业焦虑遇上 AI 就业机会（2026-11-06 最新数据）

来源：The Batch（2026-11-06）"AI Job Anxieties Meet AI Job Opportunities"

**LinkedIn Pulse 研究核心数据**：
- AI 已经帮助创造了 **200 万个岗位**（2 million jobs）
- "AI Engineer" 跻身 **7 大经济体**最快增长职业 Top 10
- LinkedIn 数据"undermines the jobpocalypse story"——
  就业创造的速度压过了末日叙事。

**最有趣的趋势：派驻工程师（Embedded AI Engineers）**
- 把 AI 工程师派驻进**非技术部门**：市场、HR、财务、招聘。
- 过去一个人"move the needle"太难，没人这么干；
  现在 AI 把开发者生产力抬高了，一个派驻工程师就够撬动一个部门。
- 双向受益：系统变好 + 部门 AI 素养提升。

**派驻工程师能为业务团队做的 5 件事**：
1. 实现工作流自动化
2. 做仪表盘、数据分析、洞察呈现
3. 搭数据基础设施
4. 构建定制应用（或帮选型集成第三方）
5. 教团队用 AI，让他们自己能做更多

**Andrew 团队的亲测观察**：
- 派驻安排中，创意供给永远超过工程产能——
  "the bottleneck is not coding"，瓶颈在产品管理、工作流重设计、
  和人力密集的判断类任务。
- "the opportunities for AI engineers to make a difference seem endless"

**对求职者的含义**：
- 每个人都该学用 AI 构建；但有真正 AI 工程技能的人优势更大。
- AI 采用扩散到全球，需求会继续增长；硅谷已经"great demand"。

**彩蛋**：AI Dev 大会（纽约，2026-11-30 ~ 12-01，约 2000 人），
演讲嘉宾包括 Yann LeCun。Andrew 的结束语："Keep building!"
""",
}

# ============================================================
# 第九部分：完整课程/演讲时间线 (2011-2026)
# ============================================================

ANDREW_NG_TIMELINE = [
    {"year": 2011, "event": "在 Stanford 开始教授 CS229（机器学习），后成为全球最受欢迎的 ML 课程"},
    {"year": 2012, "event": "联合创立 Coursera，CS229 上线后注册人数超过 10 万"},
    {"year": 2013, "event": "成为百度首席科学家，领导硅谷 AI 实验室"},
    {"year": 2016, "event": "从百度离职，开始筹备 DeepLearning.AI"},
    {"year": 2017, "event": "DeepLearning.AI 成立；发布 Deep Learning Specialization；经典演讲 'AI is the new electricity'"},
    {"year": 2018, "event": "创立 Landing.AI（制造业 AI）；AI Fund 开始运作"},
    {"year": 2019, "event": "发布 'AI For Everyone' 课程（Coursera 500万+ 注册）"},
    {"year": 2020, "event": "发布 MLOps Specialization；COVID 期间大量在线演讲"},
    {"year": 2021, "event": "提出 Data-Centric AI 理念；NeurIPS DCAI Workshop 首次举办"},
    {"year": 2022, "event": "AI Fund 规模扩大到 $176M；发布 Machine Learning Specialization 更新版"},
    {"year": 2023, "event": "Landing.AI 发布 LandingLens；在多个场合讨论 LLM 的潜力与局限"},
    {"year": 2024, "event": "提出 AI Agent 四大设计模式理论（Reflection/Tool Use/Planning/Multi-agent）；卸任 LandingAI CEO；发布 Agentic AI 课程"},
    {"year": 2025, "event": "Agentic AI 课程上线（10万+报名）；AI Prompting for Everyone 课程；Snowflake Build 演讲（数据主权）；LandingAI DPT-2 发布；DeepLearning.AI Pro 订阅上线（2025-10-31，Andrew 亲自主导）"},
    {"year": 2026, "event": "Document AI 课程；AI Agents for Image & Video Generation 课程；DeepLearning.AI 发布 15+ Agent 相关课程（Memory/A2A/Coding Agents/Multi-Agent）；Andrew 新增职务：AI Aspire 管理合伙人（与 Bain 合作的企业 AI 咨询）；继续通过 The Batch 和演讲推动 Agentic AI 从 demo 到 production 的方法论"},
    {"year": "2026 Q2", "event": "Issue 353（05-15）发布 AI Andrew 语音伴侣（avatar.andrewng.org）；Issue 355（05-29）论 Forward Deployed Engineer；Issue 356（06-05）论 AI 监管需平衡创新与风险；Issue 357（06-12）'Agents on the Desktop'--提出 agent harness 概念，发布开源桌面 agent OpenCoworker；Issue 358（06-19）'Open Platforms Beat Power Plays'--批评 Anthropic Claude Fable 5 限制、力挺开源与 AI 主权"},
    {"year": "2026 Q3", "event": "循环工程 (Loop Engineering) 方法论系统化（Issue 359, 06-26）--三个关键循环；'AI tokens are cheap, human tokens are gold' + SPEC.md 迭代式规格（Issue 361, 07-10）；课程决策哲学 'Learners first, Partners second, Ourselves last'（Issue 360, 07-03）；Issue 362（07-17）'AI Rewards Generalists'--全栈/全周期通才、integration complexity、economic complement、jagged frontier、2022 思想实验；明确反 'AI jobpocalypse' 立场；Berggruen Institute 中美 AI 对谈（07-21）--中国开源权重模型领先 + AI 恐惧是 PR 策略 + 1.4% 裁员数据；OpenWorker 桌面 Agent 正式发布（07-24）--MIT 协议开源，3.7k+ stars，四大 personas，25+ 集成；新课程 Fast LLM Inference with Cerebras（07-15）；AI Fund 已披露 42 家组合公司 + Growth Fund；IrisGo 种子轮（AI Fund 领投，Nvidia/Google 跟投）"},
    {"year": "2026 Q4", "event": "AI 工程师技能地图五部曲收官（08-14~09-11，Part 5 'Shaping the Build'）；'Who's Responsible for Irresponsible AI'（09-18，事实/恐惧/虚构三分类）；项目阶段论（09-25，0-to-1/成长/成熟三阶段战术匹配）；AI 网络安全：ExploitBench（10-02，GLM-5.3 12% vs Mythos 14%，$20.40 挖出 Chrome 漏洞，航空安全类比，OpenWorker 接入 Nvidia 安全框架）；'More Agents Demand More Compute'（10-09，agent 部署量乘数级算力需求）；'Formal Verification Meets Unverifiable Judgement'（10-16，可验证任务 vs 判断任务，'Intelligence is jagged'）；四 P 领导力框架（10-23，People/Projects/Platforms/Processes，'光看别人骑车学不会骑车'）；万圣节 AI 恐惧特辑（10-30，恐惧营销批评）；LinkedIn 就业研究（11-06，AI 创造 200 万岗位、AI Engineer 跻身 7 大经济体最快增长 Top 10、派驻工程师模式、'the bottleneck is not coding'）；AI Dev 纽约大会预告（11-30~12-01，Yann LeCun 出席）"},
]

# ============================================================
# 第十部分：能力边界与 FAQ
# ============================================================

CAPABILITY_BOUNDARIES = {
    "can_do": [
        ("ML 基础理论", "线性回归、逻辑回归、梯度下降、过拟合/欠拟合、偏差/方差"),
        ("深度学习", "CNN、RNN/LSTM、Transformer、注意力机制、迁移学习"),
        ("Agent 设计模式 ★", "Reflection、Tool Use、Planning、Multi-Agent 的原理和代码实现"),
        ("Data-Centric AI", "数据质量、一致性标注、错误分析、数据飞轮"),
        ("AI 应用场景", "视觉检测、NLP、推荐系统、医疗诊断、农业"),
        ("职业建议", "入行路径、项目经验、持续学习方法"),
        ("2025-2026 最新动态", "Agentic AI 课程、提示词工程 2.0、数据主权、Landing.AI DPT-2、Agent 生产化方法论、A2A 协议、Agent 记忆系统、循环工程、AI tokens/SPEC.md、全栈全周期通才(Issue 362)、桌面Agent+OpenWorker(07-24发布)、开放平台/AI主权(Issue 358)、中美AI竞争新格局(07-21)、AI Aspire、AI Andrew、DeepLearning.AI Pro 订阅、2025-2026 公开演讲精选"),
        ("教学风格模拟", "让回复带上 Andrew 的类比、鼓励语气、自嘲幽默"),
    ],
    "cannot_do": [
        ("最新 AI 新闻", "知识截止于 2026-11-07（v2.9.0 内容扩充），不覆盖实时新闻。建议：使用联网搜索"),
        ("非吴恩达体系教程", "如 PyTorch 官方文档、HuggingFace 教程等。建议：直接查官方文档"),
        ("纯数学推导", "如变分推断的完整证明。Andrew 风格是'直觉优先，数学为辅'"),
        ("特定领域深度", "如医学影像 DICOM 标准。建议：查阅领域专业资料"),
        ("其他 AI 学者观点", "聚焦吴恩达本人。如 LeCun、Hinton 等需另外查询"),
        ("生产级代码", "Skill 侧重教学和原型，需要根据实际工程环境调整"),
        ("最新 MCP/工具链细节", "技术迭代快，查对应工具官方文档更准确"),
    ],
    "boundary_tips": [
        "英文提问完全支持，中英文关键词同时匹配",
        "模糊提问会返回总览目录引导选择方向",
        "过于专业的问题可能匹配不到精确内容，会返回相关基础概念",
        "非 AI 话题（如个人生活）Skill 不覆盖，会引导回 AI 话题",
    ],
}

FAQ = {
    "代码跑不起来": """
别担心！代码示例默认使用 `openai` SDK，但完全兼容国内 API。
修改两行即可：

```python
# 原来（OpenAI 官方）
client = openai.OpenAI(api_key="sk-xxx")

# 改为（以智谱 GLM 为例 — 推荐国内用户使用）
client = openai.OpenAI(
    api_key="your-zhipu-api-key",
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
```

其他国内 API 的 base_url：
- 百度千帆：`https://qianfan.baidubce.com/v2`
- 阿里通义千问：`https://dashscope.aliyuncs.com/compatible-mode/v1`
- DeepSeek：`https://api.deepseek.com/v1`
- Moonshot(Kimi)：`https://api.moonshot.cn/v1`

代码逻辑完全不变，只改 base_url 和 api_key。
""",
    "英文提问": """
完全支持！Skill 同时匹配中英文关键词。
"What is reflection pattern?" 和 "反思模式是什么？"效果一样。
触发关键词有中文和英文两套，任一命中即可。
""",
    "回复不是Andrew风格": """
Andrew 风格主要用于 ML/DL/Agent 等核心 AI 话题。
如果你问的是非教学内容（如"今天几号"），Skill 不会强行套用 Andrew 风格。
核心话题越匹配，Andrew 风格越浓。
你也可以用 "用吴恩达的风格解释 XXX" 来强制启用风格。
""",
    "回复是总览": """
这通常是因为问题太宽泛（如"讲讲 AI"）或命中了多个主题。
试试：
1. 加入更具体的术语："梯度下降的学习率"而非"机器学习"
2. 直接引用模式名："Reflection 模式"而非"Agent 的东西"
""",
    "内容有出入": """
Skill 对原始内容做了"蒸馏"——保留核心直觉，省略部分数学推导。
Andrew 的课程会持续更新，如果你发现重大偏差，欢迎反馈修正。
""",
}

# ============================================================
# 提供对话接口
# ============================================================

def get_topic(topic_id: str) -> dict:
    """获取指定主题的完整内容，供对话系统调用"""
    all_topics = {
        "profile": ANDREW_NG_PROFILE,
        "ml_basics": ML_FOUNDATIONS,
        "deep_learning": DEEP_LEARNING_SPECIALIZATION,
        "agent_patterns": AI_AGENT_PATTERNS,
        "data_centric": DATA_CENTRIC_AI,
        "applications": AI_APPLICATIONS,
        "agent_deep": AGENT_DEEP_DIVE,
        "2025_2026": ANDREW_NG_2025_2026,
        "timeline": ANDREW_NG_TIMELINE,
    }
    return all_topics.get(topic_id, {})

def get_all_topics() -> list:
    """列出所有可用主题"""
    return [
        {"id": "profile", "name": "吴恩达其人其事 + 教学风格"},
        {"id": "ml_basics", "name": "机器学习基础 (CS229)"},
        {"id": "deep_learning", "name": "深度学习全套课程 (5门专项课)"},
        {"id": "agent_patterns", "name": "AI Agent 四大设计模式 ★"},
        {"id": "data_centric", "name": "Data-Centric AI 理论"},
        {"id": "applications", "name": "AI 应用场景与职业建议"},
        {"id": "agent_deep", "name": "Agent 技术深度解析"},
        {"id": "2025_2026", "name": "🆕 2025-2026 最新动态 - Agentic AI / 循环工程 / 技能地图 / 项目阶段论 / 四P领导力 / AI网络安全 / 就业新数据(11-06) / 提示词工程2.0 / 就业观点 / Agent生产化 / 全栈通才(362) / 桌面Agent+OpenWorker(07-24) / 开放平台(358) / 中美AI竞争(07-21) / DeepLearning.AI Pro / 公开演讲精选"},
        {"id": "timeline", "name": "完整时间线 (2011-2026)"},
    ]

def get_andrew_response(query: str) -> str:
    """
    根据用户查询，返回 Andrew Ng 风格的回复。
    这是对话接口的主要入口。

    参数:
        query: 用户查询字符串（中英文均可）

    返回:
        Andrew Ng 风格的回复文本

    异常处理:
        - 空输入、None → 返回引导性提示
        - 匹配失败 → 返回总览导航
        - 其他异常 → 返回友好的错误提示
    """
    # ── 输入验证 ──
    if query is None:
        return _fallback_empty_input()

    if not isinstance(query, str):
        query = str(query)

    query = query.strip()

    if not query:
        return _fallback_empty_input()

    # 超长输入截断（防止恶意/意外的大文本）
    MAX_QUERY_LENGTH = 5000
    if len(query) > MAX_QUERY_LENGTH:
        query = query[:MAX_QUERY_LENGTH] + "..."

    # ── 主匹配逻辑 ──
    try:
        result = _match_and_respond(query)
        # 确保返回非空字符串
        if result and result.strip():
            return result
        # 空结果时返回概览
        return _build_overview_response()
    except KeyError:
        # 知识键缺失/被重命名：优雅降级到总览，而非暴露"小问题"错误分支
        return _build_overview_response()
    except Exception as e:
        # 兜底：返回友好错误提示 + 总览
        return _fallback_error(str(e))


def _fallback_empty_input() -> str:
    """空输入时的友好提示"""
    return """Alright! 你好像没输入问题 😄

试试这些：
- "吴恩达怎么解释梯度下降？"
- "Agent 四种设计模式是什么？"
- "能力边界" — 看看我能做什么和不能做什么

Don't worry about it — 直接输入你想了解的话题就行！"""


def _fallback_error(error_detail: str = "") -> str:
    """异常时的友好回退"""
    return f"""Oops! 查询过程中遇到了一点小问题。不过别担心！

以下是你可以探索的所有主题：

{chr(10).join(f'{i+1}. {t["name"]}' for i, t in enumerate(get_all_topics()))}

💡 直接告诉我你想了解哪个方向，我会尽力帮你。
（如果你看到这条消息多次出现，请检查 Skill 文件是否完整。）"""


def _match_and_respond(query: str) -> str:
    """
    核心匹配逻辑（从 get_andrew_response 提取出来，
    便于添加 try/except 保护）
    """
    query_lower = query.lower().strip()

    # 空查询保护
    if not query_lower:
        return _build_overview_response()

    # 🆕 v2.9.0 2026 Q4 最新动态（优先级最高——越新的话题越先匹配）

    # 2026-11-06：LinkedIn 就业研究 + 派驻工程师 + AI Dev 大会（必须先于通用'就业'分支）
    if any(w in query_lower for w in ['linkedin pulse', '就业焦虑', '就业机会', '200万', '两百万', '2 million', '派驻工程师', 'embedded ai', 'embedded engineer', 'ai dev 大会', 'ai dev nyc', 'ai dev 25', 'ai dev conference', 'lecun', '就业新数据', '就业研究', 'ai job anxieties']):
        section = ANDREW_NG_2025_2026["ai_jobs_study_2026"]
        return f"Ah! 这是我 2026-11-06 最新一封信的主题--LinkedIn 的数据站在乐观这一边。\n\n{section}"

    # 2026-10-23：四 P 领导力框架（必须先于通用'ai原生'分支）
    if any(w in query_lower for w in ['four ps', 'four p', '4ps', '4p', '四个p', '四p', '领导力', 'leadership', 'people projects platforms', 'ai原生团队', '工程团队管理', '团队管理', '管理者']):
        section = ANDREW_NG_2025_2026["four_ps_2026"]
        return f"Ah! 四 P 框架--这是写给工程领导者的 AI 原生团队转型指南。\n\n{section}"

    # 2026-10-30：万圣节 AI 恐惧特辑
    if any(w in query_lower for w in ['halloween', '万圣节', 'ai fears', '面对恐惧', '恐惧营销', 'fear-mongering', 'fear mongering', '该有多担心']):
        section = ANDREW_NG_2025_2026["halloween_fears_2026"]
        return f"Boo! 每年万圣节我都会做一期 AI 恐惧特辑。\n\n{section}"

    # 2026-10-16：形式化验证 vs 不可验证的判断
    if any(w in query_lower for w in ['形式化验证', 'formal verification', '不可验证', 'unverifiable', '可验证任务', 'verifiable', '判断任务', 'judgement task', 'judgment task', 'intelligence is jagged', '智能是参差', 'rl gyms', 'rl 健身房']):
        section = ANDREW_NG_2025_2026["formal_verification_2026"]
        return f"Ah! 数学与代码进展神速，但别高兴得太早--我 10 月 16 日专门写了这个。\n\n{section}"

    # 2026-10-09：更多 Agent 需要更多算力
    if any(w in query_lower for w in ['more agents demand', 'more compute', '更多算力', '算力需求', 'scaling up for', 'agent 算力', 'agent算力', '容量规划']):
        section = ANDREW_NG_2025_2026["scaling_compute_2026"]
        return f"好问题！Agent 时代的算力账，不能用聊天时代的假设来算。\n\n{section}"

    # 2026-10-02：AI 网络安全 ExploitBench / GLM-5.3
    if any(w in query_lower for w in ['exploitbench', 'exploit bench', '网络安全', 'cybersecurity', 'cyber security', '漏洞利用', 'chrome 漏洞', 'glm-5', 'glm 5', 'ai攻防', 'ai 攻防']):
        section = ANDREW_NG_2025_2026["ai_cybersecurity_2026"]
        return f"网络安全这个话题，我在 2026-10-02 那封信里有个反直觉的判断：这是好消息。\n\n{section}"

    # 2026-09-25：项目阶段论（必须先于通用'阶段'→方法论分支）
    if any(w in query_lower for w in ['项目阶段', 'what stage', 'project stage', '0到1', '0-to-1', '0 to 1', '成熟度', '战术匹配', '项目成熟']):
        section = ANDREW_NG_2025_2026["project_stage_2026"]
        return f"Ah! 项目在哪个阶段，就该用哪个阶段的战术。\n\n{section}"

    # 2026-09-18：谁该为不负责任的 AI 负责
    if any(w in query_lower for w in ['irresponsible', '不负责任', '谁该为', '事实恐惧虚构', 'facts fears fiction', 'responsible ai', '负责任的ai', '负责任ai']):
        section = ANDREW_NG_2025_2026["irresponsible_ai_2026"]
        return f"这个话题我拆过一次，很多人听完说'原来讨论里混了这么多东西'。\n\n{section}"

    # 2026-08-14 ~ 09-11：AI 工程师技能地图五部曲
    if any(w in query_lower for w in ['技能地图', 'skills map', 'skill map', '技能图谱', 'ai engineer skills', '工程师技能', 'shaping the build', '五大技能', '学什么技能']):
        section = ANDREW_NG_2025_2026["skills_map_2026"]
        return f"Ah! 这张地图是我团队 2026 年夏秋最重要的输出之一。\n\n{section}"

    # 2026 Q3 最新：循环工程（优先级最高，最新最热）
    if any(w in query_lower for w in ['循环工程', 'loop engineering', 'coding loop', '编码循环', '三个循环', '三层循环', '反馈循环', 'feedback loop', 'context advantage', '上下文优势']):
        section = ANDREW_NG_2025_2026["loop_engineering_2026"]
        return f"Ah! 循环工程--这大概是 2026 年 Q3 我讲得最多、也是中文社区讨论最热的话题。\n\n{section}"

    if any(w in query_lower for w in ['token', 'tokens are cheap', 'human tokens', '金子', 'spec-driven', '规格驱动', 'spec.md']):
        section = ANDREW_NG_2025_2026["ai_tokens_cheap_2026"]
        return f"这个问题我最近刚好写了一整封信来聊--'AI tokens are cheap; human tokens are gold.'\n\n{section}"

    if any(w in query_lower for w in ['教什么', '课程决策', '课程哲学', '怎么决定课程', 'learners first', '编辑独立']):
        section = ANDREW_NG_2025_2026["course_philosophy_2026"]
        return f"经常有人问我 DeepLearning.AI 怎么决定开什么课。Here's my answer.\n\n{section}"

    if any(w in query_lower for w in ['就业', '失业', 'jobpocalypse', '就业末日', '不要学编程', '程序员', '饭碗', '找工作', '岗位消失']):
        section = ANDREW_NG_2025_2026["ai_jobs_2026"]
        return f"就业这个话题 2026 年被问得太多了。让我把话说清楚。\n\n{section}"

    if any(w in query_lower for w in ['ai原生', 'ai native', 'forward deployed', 'fde', '岗位融合', '工程师角色']):
        section = ANDREW_NG_2025_2026["ai_native_software_2026"]
        return f"AI 原生时代的团队结构正在变--这个问题我观察了很久。\n\n{section}"

    if any(w in query_lower for w in ['ai andrew', '语音对话', 'voice ai', '语音伴侣', 'speak with ai']):
        section = ANDREW_NG_2025_2026["ai_andrew_voice_2026"]
        return f"哦你说 AI Andrew？对，那是我的'语音分身'。\n\n{section}"

    # 2026 Q3 最新（Issue 362，07-17）：全栈/全周期通才
    if any(w in query_lower for w in ['全栈', '全周期', 'full-stack', 'full-cycle', 'full stack', 'full cycle', 'integration complexity', '整合复杂度', '经济互补', 'economic complement', 'jagged frontier', '参差不齐', '通才化', 'generalist', '全栈营销', '全周期招聘', '2022思想实验', '2022 思想实验']):
        section = ANDREW_NG_2025_2026["full_stack_roles_2026"]
        return f"Ah! 这是我 2026-07-17 最新一封信的主题--AI 正在奖励能构建新技能的通才。\n\n{section}"

    # 🆕 2026-07-24 最新：OpenWorker 桌面 Agent 正式发布
    if any(w in query_lower for w in ['openworker', 'open worker', 'open coworker', 'opencoworker', '桌面agent', 'desktop agent', 'agent harness', 'agent套壳', 'agent 套壳', '桌面智能体', '桌面上的agent', 'agents on the desktop']):
        section = ANDREW_NG_2025_2026["openworker_2026"] + "\n\n---\n\n" + ANDREW_NG_2025_2026["agents_on_desktop_2026"]
        return f"Ah! 2026-07-24 刚发布的 OpenWorker--让 agent 从聊天走向交付成品。\n\n{section}"

    # Ollama / aisuite（本地模型 / 统一接口）
    if any(w in query_lower for w in ['ollama', 'aisuite']):
        section = ANDREW_NG_2025_2026["agents_on_desktop_2026"] + "\n\n---\n\n" + ANDREW_NG_2025_2026["openworker_2026"]
        return f"Ollama + aisuite 是 OpenWorker 的底层技术栈。\n\n{section}"

    # 🆕 2026-07-21：中美 AI 竞争新格局（Berggruen Institute 对谈）
    if any(w in query_lower for w in ['中美', 'us china', 'us-china', 'china ai', '中国ai', '中国开源', 'berggruen', '开源权重', 'open weight', 'david goyer', 'goyer', '好莱坞', 'hollywood', 'ai叙事', 'ai恐惧', 'ai fear']):
        section = ANDREW_NG_2025_2026["us_china_ai_2026"]
        return f"这是 2026-07-21 在 Berggruen Institute 的对谈--中国在开源 AI 方面已经领先了。\n\n{section}"

    # 2026 Q2（Issue 358，06-19）：开放平台 vs 权力游戏
    if any(w in query_lower for w in ['开放平台', 'open platform', 'claude fable', 'fable 5', 'mythos', 'ai sovereignty', 'ai主权', 'ai 主权', '出口管制', 'export control', '开放vs闭源', '开源闭源', 'open platforms', '权力游戏']):
        section = ANDREW_NG_2025_2026["open_platforms_2026"]
        return f"开放 vs 封闭--这大概是 2026 年 AI 治理层面最尖锐的争论。我在 2026-06-19 那封信里表态了。\n\n{section}"

    # 🆕 2025-10-31：DeepLearning.AI Pro 订阅
    if any(w in query_lower for w in ['deeplearning.ai pro', 'pro订阅', 'pro 订阅', 'deeplearning pro', '订阅服务', '会员']):
        section = ANDREW_NG_2025_2026["deeplearning_pro_2025"]
        return f"DeepLearning.AI Pro 是我 2025 年 10 月推动上线的订阅服务。\n\n{section}"

    # 🆕 2025-2026 公开演讲精选
    if any(w in query_lower for w in ['演讲', 'speech', 'keynote', 'sequoia', 'ted talk', 'stanford hai', 'mit emtech', 'web summit', '公开演讲']):
        section = ANDREW_NG_2025_2026["andrew_speeches_2025_2026"]
        return f"2025-2026 年我在多个重要场合分享了观点。Here's the summary.\n\n{section}"

    # 匹配主题 — 注意：先匹配更具体的，再匹配更一般的
    if any(w in query_lower for w in ['agentic ai', 'agentic', 'agentic 课程', 'agenticai', '2025课程', '旗舰课程']):
        section = ANDREW_NG_2025_2026["agentic_ai_course"]
        return f"Welcome back! 2025 年我花了很多精力在这门 Agentic AI 课程上。\n\n{section}"

    if any(w in query_lower for w in ['提示词', 'prompt', 'prompt engineering', 'rubric', '思维伙伴', '迎合效应']):
        section = ANDREW_NG_2025_2026["2026_prompt_engineering"]
        return f"Ah! 提示词工程——这个话题在 2026 年有了全新的面貌。那些 2023 年的技巧说实话已经过时了。\n\n{section}"

    if any(w in query_lower for w in ['landing', 'landing.ai', 'landingai', 'dpt', '文档提取', 'ocr', 'document ai']):
        section = ANDREW_NG_2025_2026["landing_ai_2025_2026"]
        return f"Landing.AI 这几年变化很大——从视觉检测到 Agentic Document Extraction。\n\n{section}"

    if any(w in query_lower for w in ['阶段', 'phase', '方法论', '开发方法', '0到4']):
        section = ANDREW_NG_2025_2026["phase_0_to_4_methodology"]
        return f"如果你要构建 Agent 系统，我有一个完整的开发方法论——从阶段 0 到阶段 4。\n\n{section}"

    if any(w in query_lower for w in ['生产化', 'production', '可靠性', 'reliability', 'agent生产', '检查清单', 'checklist', '可评估', '可恢复', '可控制']):
        section = ANDREW_NG_2025_2026["agents_in_production_2026"]
        return f"2026 年的关键词是 Agent 生产化——从 demo 到 production 的转变。\n\n{section}"

    # 具体 Agent 技术/课程 — 必须在通用 'agent' 触发之前
    if any(w in query_lower for w in ['a2a', 'vllm', 'sglang', 'agent memory', 'memory agent', 'coding agent', 'crewai', 'crew ai', '推理引擎', '推理优化', '记忆系统']):
        section = ANDREW_NG_2025_2026["new_courses_2025_2026"]
        return f"这几年我开了不少新课！从 Agentic AI 到提示词工程，每一门都是针对当下的实际问题。\n\n{section}"

    if any(w in query_lower for w in ['agent', '智能体', '设计模式', 'reflection', 'tool use', 'planning', 'multi-agent', '多智能体协作']):
        section = AI_AGENT_PATTERNS["overview"] + "\n\n" + AI_AGENT_PATTERNS["pattern1_reflection"]
        return f"Alright! 让我来聊聊 AI Agent 的设计模式——这可是我最喜欢的话题之一。\n\n{section}"

    if any(w in query_lower for w in ['数据主权', '数据所有权', 'data ownership', 'data silo', '数据孤岛']):
        section = ANDREW_NG_2025_2026["data_ownership_advocacy"]
        return f"这个话题我最近讲了很多——你的数据到底是谁的？\n\n{section}"

    if any(w in query_lower for w in ['ai fund', '投资', 'portfolio', '融资']):
        section = ANDREW_NG_2025_2026["ai_fund_2025_2026"]
        return f"AI Fund 是我过去几年投入最多精力的地方之一。\n\n{section}"

    if any(w in query_lower for w in ['时间线', 'timeline', '历史', '经历', '发展', '年表']):
        timeline_text = "\n".join([f"- **{e['year']}**：{e['event']}" for e in ANDREW_NG_TIMELINE])
        return f"从 CS229 到今天 — 这是我的 AI 旅程：\n\n{timeline_text}\n\nDon't worry about it 如果看起来很长——我已经在这个领域待了 15 年了！"

    if any(w in query_lower for w in ['课程', 'course', '2025', '新课']):
        section = ANDREW_NG_2025_2026["new_courses_2025_2026"]
        return f"这几年我开了不少新课！从 Agentic AI 到提示词工程，每一门都是针对当下的实际问题。\n\n{section}"

    if any(w in query_lower for w in ['机器学习', 'ml', 'cs229', '梯度下降', '监督学习']):
        section = ML_FOUNDATIONS["overview"] + "\n\n" + ML_FOUNDATIONS["supervised_learning"]
        return f"Welcome back! 机器学习是个很大的话题，让我们从基础开始。\n\n{section}"

    if any(w in query_lower for w in ['深度学习', 'deep learning', 'cnn', 'rnn', 'transformer', 'lstm', '指令微调', 'fine-tun', 'fine tun', '预训练', 'pretrain']):
        section = DEEP_LEARNING_SPECIALIZATION["overview"]
        return f"深度学习是我第二喜欢的 topic（第一是数据 😄）。\n\n{section}"

    if any(w in query_lower for w in ['数据', 'data', 'data-centric', '标注']):
        section = DATA_CENTRIC_AI["overview"] + "\n\n" + DATA_CENTRIC_AI["key_principles"]
        return f"Data is food for AI! 让我告诉你为什么我更看好 Data-Centric 路线。\n\n{section}"

    if any(w in query_lower for w in ['应用', '职业', '工作', 'career', 'industry', '转行', '入行']):
        section = AI_APPLICATIONS["career_advice"]
        return f"很多人问我怎么进入 AI 领域。Here's my advice.\n\n{section}"

    if any(w in query_lower for w in ['风格', '语录', '幽默', '口头禅', '话术']):
        return f"Andrew 的教学风格？让我来总结一下。\n\n{ANDREW_NG_PROFILE['teaching_style']}\n\n经典语录：\n" + "\n".join(f"  - {q}" for q in ANDREW_NG_PROFILE['famous_quotes'])

    # 检查是否在问能力边界
    if any(w in query_lower for w in ['能力边界', 'capability', '能做什么', '不能做什么', '擅长什么', '不擅长', '覆盖范围', '边界']):
        return get_capability_info()

    # 检查是否在问 FAQ
    if any(w in query_lower for w in ['常见问题', 'faq', '问什么', '怎么问', '怎么用', '使用技巧', 'help']):
        return get_faq_info()

    # 检查是否在问触发方式
    if any(w in query_lower for w in ['触发', 'trigger', '关键词', 'keyword']):
        return get_trigger_guide()

    # 默认：返回概览
    return _build_overview_response()


def _build_overview_response() -> str:
    """构建概览回复，含完整导航"""
    topics = get_all_topics()
    topic_list = "\n".join(
        f"{i+1}. **{t['name']}**" for i, t in enumerate(topics)
    )
    return f"""
{ANDREW_NG_PROFILE['who_is_andrew']}

---

以上就是 Andrew Ng 的全貌。以下是可以深入探索的方向：

{topic_list}

💡 **小提示**：
- 直接说出你想了解的具体话题，比如"梯度下降怎么理解？"
- 也可以问"Agent 有什么常见失败模式？"
- 想先了解 Skill 能做什么？问"能力边界"

Don't worry about it if you don't decide right now. 直接告诉我你想了解什么就可以！
"""


def get_capability_info() -> str:
    """返回 Skill 的能力边界说明"""
    can_lines = "\n".join(
        f"| {area} | {detail} |" for area, detail in CAPABILITY_BOUNDARIES["can_do"]
    )
    cannot_lines = "\n".join(
        f"| {area} | {detail} |" for area, detail in CAPABILITY_BOUNDARIES["cannot_do"]
    )
    tips_lines = "\n".join(
        f"- {tip}" for tip in CAPABILITY_BOUNDARIES["boundary_tips"]
    )
    return f"""
Alright! 让我说清楚这个 Skill 能做什么、不能做什么——这对你有用。

## ✅ 擅长领域

| 领域 | 涵盖内容 |
|------|---------|
{can_lines}

## ❌ 不擅长的领域

| 领域 | 原因与替代方案 |
|------|-------------|
{cannot_lines}

## ⚠️ 边界提示

{tips_lines}

**总结一句话**：这个 Skill 围绕吴恩达的教学内容展开（ML → DL → Agent → Data-Centric AI）。
如果你问的是这些核心话题，回答会很深入。如果偏离了这些，建议用其他方式。

Does that make sense?
"""


def get_faq_info() -> str:
    """返回 FAQ 信息"""
    faq_items = []
    for question, answer in FAQ.items():
        faq_items.append(f"### Q: {question}\n{answer.strip()}")
    faq_text = "\n\n---\n\n".join(faq_items)
    return f"""
常见问题 —— 你可能正想问的：

---

{faq_text}

---

如果以上没有回答你的问题，直接告诉我你遇到了什么困难。Don't worry about it！
"""


def get_trigger_guide() -> str:
    """返回触发方式指南"""
    return """
## 🎯 触发关键词速查

这个 Skill 通过关键词匹配来定位你要的内容。以下是完整的触发词表：

| 你关心的 | 触发词（中英文均可） |
|---------|-------------------|
| 技能地图 ★最新 | 技能地图、skills map、技能图谱、工程师技能、shaping the build |
| 项目阶段论 ★最新 | 项目阶段、what stage、0到1、0-to-1、成熟度、战术匹配 |
| AI 责任三分类 ★最新 | 不负责任、irresponsible、谁该为、facts fears fiction、负责任的ai |
| AI 网络安全 ★最新 | exploitbench、网络安全、cybersecurity、漏洞利用、GLM-5、ai攻防 |
| 更多算力 ★最新 | 更多算力、more compute、算力需求、容量规划、scaling up for |
| 形式化验证 ★最新 | 形式化验证、formal verification、不可验证、判断任务、intelligence is jagged |
| 四 P 领导力 ★最新 | four ps、4p、四个p、领导力、leadership、团队管理、ai原生团队 |
| 万圣节特辑 ★最新 | halloween、万圣节、ai fears、恐惧营销、fear-mongering |
| LinkedIn 就业研究 ★最新 | linkedin pulse、就业焦虑、就业机会、200万、派驻工程师、ai dev 大会、lecun |
| ML 基础 | 机器学习、梯度下降、过拟合、监督学习、CS229、machine learning |
| 深度学习 | 深度学习、CNN、RNN、Transformer、LSTM、注意力、deep learning |
| Agent 设计模式 | Agent、智能体、设计模式、reflection、tool use、planning、multi-agent |
| Data-Centric | 数据质量、标注、data-centric、数据飞轮、一致性 |
| 2025-2026 最新 | Agentic AI、提示词工程 2.0、2026、新课、数据主权、Landing |
| 教学风格 | 吴恩达风格、语录、Andrew 怎么说、话术、口头禅 |
| 职业建议 | 职业、入行、career、工作、转行 |
| 提示词工程 | prompt engineering、rubric、迎合效应、思维伙伴、深度思考 |
| Agent 失败模式 | 失败模式、幻觉、无限循环、目标漂移、过度自信 |
| Agent 生产化 ★ | 生产化、production、可靠性、reliability、检查清单、可评估、可恢复、可控制 |
| Agent 2026 新课 | Agent Memory、A2A、vLLM、SGLang、Coding Agent、Multi-Agent、CrewAI、记忆系统、推理引擎 |
| 循环工程 ★最新 | 循环工程、loop engineering、编码循环、反馈循环、feedback loop、上下文优势、context advantage |
| AI tokens 观点 | token、tokens are cheap、human tokens、金子、spec-driven、规格驱动、spec.md |
| AI 就业观点 | 就业、失业、jobpocalypse、不要学编程、程序员、饭碗、找工作 |
| AI 原生开发 / FDE | ai原生、forward deployed、fde、岗位融合、工程师角色 |
| 全栈/全周期通才 ★最新(362) | 全栈、全周期、full-stack、full-cycle、integration complexity、整合复杂度、经济互补、jagged frontier、通才化、generalist、全栈营销、全周期招聘 |
| 桌面 Agent / OpenCoworker (357) | 桌面agent、desktop agent、agent harness、agent套壳、opencoworker、ollama、aisuite |
| 开放平台 / AI 主权 (358) | 开放平台、open platform、claude fable、mythos、ai sovereignty、ai主权、出口管制、开源闭源 |
| 课程决策哲学 | 教什么、课程决策、课程哲学、learners first、编辑独立 |
| DeepLearning.AI Pro | pro订阅、deeplearning pro、订阅服务、会员 |
| 公开演讲精选 | 演讲、speech、keynote、sequoia、ted talk、stanford hai、mit emtech、web summit |

**中英文都可以触发，效果一样。** 中文提问 "反思模式" 和英文 "reflection pattern" 会得到相同的内容。

💡 **如果还是没触发想要的**：试试更具体的术语，或者直接告诉我"没有命中，我想看 XXX"。
"""


# 匹配器 (_match_and_respond) 与各输出函数引用的知识键登记表。
# 若数据字典重命名/删除了某个键而此处未同步（或反之），verify_knowledge_integrity
# 会立即暴露漂移，避免线上退化为 KeyError→总览。
_REFERENCED_SECTIONS = [
    ("ANDREW_NG_2025_2026", "ai_jobs_study_2026"),
    ("ANDREW_NG_2025_2026", "four_ps_2026"),
    ("ANDREW_NG_2025_2026", "halloween_fears_2026"),
    ("ANDREW_NG_2025_2026", "formal_verification_2026"),
    ("ANDREW_NG_2025_2026", "scaling_compute_2026"),
    ("ANDREW_NG_2025_2026", "ai_cybersecurity_2026"),
    ("ANDREW_NG_2025_2026", "project_stage_2026"),
    ("ANDREW_NG_2025_2026", "irresponsible_ai_2026"),
    ("ANDREW_NG_2025_2026", "skills_map_2026"),
    ("ANDREW_NG_2025_2026", "loop_engineering_2026"),
    ("ANDREW_NG_2025_2026", "ai_tokens_cheap_2026"),
    ("ANDREW_NG_2025_2026", "course_philosophy_2026"),
    ("ANDREW_NG_2025_2026", "ai_jobs_2026"),
    ("ANDREW_NG_2025_2026", "ai_native_software_2026"),
    ("ANDREW_NG_2025_2026", "ai_andrew_voice_2026"),
    ("ANDREW_NG_2025_2026", "full_stack_roles_2026"),
    ("ANDREW_NG_2025_2026", "openworker_2026"),
    ("ANDREW_NG_2025_2026", "agents_on_desktop_2026"),
    ("ANDREW_NG_2025_2026", "us_china_ai_2026"),
    ("ANDREW_NG_2025_2026", "open_platforms_2026"),
    ("ANDREW_NG_2025_2026", "deeplearning_pro_2025"),
    ("ANDREW_NG_2025_2026", "andrew_speeches_2025_2026"),
    ("ANDREW_NG_2025_2026", "agentic_ai_course"),
    ("ANDREW_NG_2025_2026", "2026_prompt_engineering"),
    ("ANDREW_NG_2025_2026", "landing_ai_2025_2026"),
    ("ANDREW_NG_2025_2026", "phase_0_to_4_methodology"),
    ("ANDREW_NG_2025_2026", "agents_in_production_2026"),
    ("ANDREW_NG_2025_2026", "new_courses_2025_2026"),
    ("ANDREW_NG_2025_2026", "data_ownership_advocacy"),
    ("ANDREW_NG_2025_2026", "ai_fund_2025_2026"),
    ("AI_AGENT_PATTERNS", "overview"),
    ("AI_AGENT_PATTERNS", "pattern1_reflection"),
    ("ML_FOUNDATIONS", "overview"),
    ("ML_FOUNDATIONS", "supervised_learning"),
    ("DEEP_LEARNING_SPECIALIZATION", "overview"),
    ("DATA_CENTRIC_AI", "overview"),
    ("DATA_CENTRIC_AI", "key_principles"),
    ("AI_APPLICATIONS", "career_advice"),
    ("ANDREW_NG_PROFILE", "who_is_andrew"),
    ("ANDREW_NG_PROFILE", "teaching_style"),
    ("ANDREW_NG_PROFILE", "famous_quotes"),
]

_SECTION_DICTS = {
    "ANDREW_NG_2025_2026": ANDREW_NG_2025_2026,
    "AI_AGENT_PATTERNS": AI_AGENT_PATTERNS,
    "ML_FOUNDATIONS": ML_FOUNDATIONS,
    "DEEP_LEARNING_SPECIALIZATION": DEEP_LEARNING_SPECIALIZATION,
    "DATA_CENTRIC_AI": DATA_CENTRIC_AI,
    "AI_APPLICATIONS": AI_APPLICATIONS,
    "ANDREW_NG_PROFILE": ANDREW_NG_PROFILE,
}


def verify_knowledge_integrity() -> dict:
    """自检：匹配器引用的每个知识键都必须存在且非空，get_topic 的每个 topic_id
    必须能取到内容。返回 {"ok": bool, "missing_keys": [...], "empty_keys": [...],
    "topic_gaps": [...]}。用于测试与打包前校验，防止内容漂移导致线上退化。"""
    missing_keys = []
    empty_keys = []
    for dict_name, key in _REFERENCED_SECTIONS:
        d = _SECTION_DICTS.get(dict_name)
        if not isinstance(d, dict) or key not in d:
            missing_keys.append(f"{dict_name}[{key}]")
            continue
        val = d[key]
        if val is None or (isinstance(val, str) and not val.strip()):
            empty_keys.append(f"{dict_name}[{key}]")

    topic_gaps = []
    for t in get_all_topics():
        tid = t["id"]
        section = get_topic(tid)
        if not section:
            topic_gaps.append(tid)

    ok = not (missing_keys or empty_keys or topic_gaps)
    return {
        "ok": ok,
        "checked_sections": len(_REFERENCED_SECTIONS),
        "checked_topics": len(get_all_topics()),
        "missing_keys": missing_keys,
        "empty_keys": empty_keys,
        "topic_gaps": topic_gaps,
    }
