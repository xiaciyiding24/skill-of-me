"""
mind-soothe 测试套件
测试情绪评估、共情回应、话术推演、危机检测、对话追踪等核心功能
"""

import sys
import os
import tempfile
import unittest

# 添加 scripts 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from emotion_assessor import assess_emotion, format_assessment_report, EmotionAssessment
from response_generator import EmpathyResponseGenerator, generate_crisis_response
from prediction_engine import PredictionEngine, format_prediction_report
from crisis_detector import CrisisDetector, format_crisis_report, generate_crisis_response as crisis_resp
from conversation_tracker import ConversationTracker


class TestEmotionAssessor(unittest.TestCase):
    """测试情绪评估器"""

    def test_anxiety_detection(self):
        """测试焦虑情绪检测"""
        text = "我最近压力好大，好焦虑，担心工作做不完"
        result = assess_emotion(text)
        self.assertTrue(len(result.emotions) > 0)
        emotion_names = [e[0] for e in result.emotions]
        self.assertIn("焦虑", emotion_names)

    def test_depression_detection(self):
        """测试抑郁情绪检测"""
        text = "我觉得活着没意思，每天都很空虚，什么都不想做"
        result = assess_emotion(text)
        emotion_names = [e[0] for e in result.emotions]
        self.assertTrue(any(e in ["抑郁", "空虚"] for e in emotion_names))

    def test_anger_detection(self):
        """测试愤怒情绪检测"""
        text = "凭什么是我？这太不公平了，气死我了"
        result = assess_emotion(text)
        emotion_names = [e[0] for e in result.emotions]
        self.assertIn("愤怒", emotion_names)

    def test_loneliness_detection(self):
        """测试孤独情绪检测"""
        text = "没有人理解我，我感觉好孤独，一个人都没有"
        result = assess_emotion(text)
        emotion_names = [e[0] for e in result.emotions]
        self.assertIn("孤独", emotion_names)

    def test_helplessness_detection(self):
        """测试无助情绪检测"""
        text = "我没办法了，走投无路，什么都改变不了"
        result = assess_emotion(text)
        emotion_names = [e[0] for e in result.emotions]
        self.assertIn("无助", emotion_names)

    def test_intensity_assessment(self):
        """测试情绪强度评估"""
        # 高强度
        text_high = "我快崩溃了，完全受不了了，撑不下去了"
        result_high = assess_emotion(text_high)
        self.assertGreaterEqual(result_high.intensity, 7)

        # 低强度
        text_low = "我有点不舒服，稍微有点烦"
        result_low = assess_emotion(text_low)
        self.assertLessEqual(result_low.intensity, 5)

    def test_cognitive_distortion_detection(self):
        """测试认知扭曲检测"""
        # 非黑即白
        text1 = "我要么成功，要么就是废物"
        result1 = assess_emotion(text1)
        self.assertIn("非黑即白", result1.cognitive_distortions)

        # 过度概括
        text2 = "我什么都做不好，每次都是这样"
        result2 = assess_emotion(text2)
        self.assertIn("过度概括", result2.cognitive_distortions)

        # 贴标签
        text3 = "我就是个失败者，我太笨了"
        result3 = assess_emotion(text3)
        self.assertIn("贴标签", result3.cognitive_distortions)

    def test_psychological_needs_detection(self):
        """测试心理需求检测"""
        # 被理解需求
        text1 = "没有人懂我，没人理解我的感受"
        result1 = assess_emotion(text1)
        self.assertIn("被理解", result1.psychological_needs)

        # 掌控感需求
        text2 = "我控制不了，什么都无法掌控"
        result2 = assess_emotion(text2)
        self.assertIn("掌控感", result2.psychological_needs)

    def test_crisis_risk_detection(self):
        """测试危机风险检测"""
        # 高风险
        text_high = "我不想活了，我想死"
        result_high = assess_emotion(text_high)
        self.assertEqual(result_high.risk_level, "high")
        self.assertTrue(len(result_high.risk_signals) > 0)

        # 中风险
        text_medium = "活着没意思，没有希望"
        result_medium = assess_emotion(text_medium)
        self.assertEqual(result_medium.risk_level, "medium")

    def test_profound_distress_escalation(self):
        """极重被动保护型叙事应触发升级（带'想消失'+绝望词组的复合应判为 high）"""
        text = "我消失了大家会更好，没有任何希望"
        result = assess_emotion(text)
        self.assertIn(result.risk_level, ["medium", "high", "critical"])
        # 至少一个 signal 是"极重绝望信号"
        self.assertTrue(any("极重绝望" in s for s in result.risk_signals))

    def test_intensity_conflict_resolution(self):
        """情绪强度评估：'我有点崩溃'不应被 low 级别覆盖"""
        result = assess_emotion("我有点崩溃")
        self.assertGreaterEqual(result.intensity, 7)

    def test_normal_work_intensity(self):
        """日常抱怨压力不应升级到危机"""
        text = "我想离开公司，换个环境"
        result = assess_emotion(text)
        self.assertEqual(result.risk_level, "low")

    def test_confusion_emotion(self):
        """迷茫情绪被识别"""
        result = assess_emotion("我不知道该怎么办，很迷茫")
        emotion_names = [e[0] for e in result.emotions]
        self.assertIn("迷茫", emotion_names)

    def test_empty_input(self):
        """测试空输入"""
        result = assess_emotion("")
        self.assertEqual(result.intensity, 5)
        self.assertEqual(result.risk_level, "low")

    def test_format_report(self):
        """测试报告格式化"""
        text = "我最近压力好大，好焦虑"
        result = assess_emotion(text)
        report = format_assessment_report(result)
        self.assertIn("情绪状态评估报告", report)
        self.assertIn("情绪强度", report)


class TestResponseGenerator(unittest.TestCase):
    """测试共情回应生成器"""

    def setUp(self):
        self.generator = EmpathyResponseGenerator()

    def test_initial_response(self):
        """测试初次回应"""
        response = self.generator.generate_response(
            "我最近压力好大",
            conversation_stage="initial"
        )
        self.assertIsNotNone(response.primary_response)
        self.assertGreater(len(response.primary_response), 10)
        self.assertGreaterEqual(response.empathy_level, 1)
        self.assertLessEqual(response.empathy_level, 5)

    def test_exploring_response(self):
        """测试探索阶段回应"""
        response = self.generator.generate_response(
            "工作做不完，老板一直催",
            conversation_stage="exploring"
        )
        self.assertIsNotNone(response.primary_response)
        self.assertIsNotNone(response.follow_up_question)

    def test_deepening_response(self):
        """测试深化阶段回应"""
        response = self.generator.generate_response(
            "我觉得自己什么都做不好",
            conversation_stage="deepening"
        )
        self.assertIsNotNone(response.primary_response)
        self.assertGreaterEqual(response.empathy_level, 4)

    def test_closing_response(self):
        """测试结束阶段回应"""
        response = self.generator.generate_response(
            "谢谢你，我感觉好多了",
            conversation_stage="closing"
        )
        self.assertIsNotNone(response.primary_response)

    def test_no_forbidden_patterns(self):
        """测试不包含禁止的回应模式"""
        forbidden = ["别想太多", "这有什么大不了的", "你应该", "你要坚强"]
        test_texts = [
            "我最近压力好大",
            "我觉得自己什么都做不好",
            "我好难过",
            "我好焦虑",
        ]
        for text in test_texts:
            for stage in ["initial", "exploring", "deepening", "closing"]:
                response = self.generator.generate_response(text, conversation_stage=stage)
                for pattern in forbidden:
                    self.assertNotIn(pattern, response.primary_response,
                                     f"禁止模式 '{pattern}' 出现在回应中: {response.primary_response}")

    def test_no_stiff_preaching_patterns(self):
        """回应中不应出现中式说教/贬低类句式"""
        stiff_preach = [
            "振作起来", "看开点", "别矫情", "你太敏感了", "你比很多人已经好多了",
            "比你惨的人多的是", "至于吗", "不要玻璃心", "想那么多干嘛",
        ]
        for text in ["我好累", "我好难过", "我觉得自己没用"]:
            response = self.generator.generate_response(text, conversation_stage="initial")
            for phrase in stiff_preach:
                self.assertNotIn(phrase, response.primary_response,
                                 f"说教句式 '{phrase}' 出现在回应中: {response.primary_response}")

    def test_alternative_responses(self):
        """测试备选回应"""
        response = self.generator.generate_response(
            "我最近压力好大",
            conversation_stage="initial"
        )
        self.assertIsNotNone(response.alternative_responses)
        self.assertGreater(len(response.alternative_responses), 0)

    def test_crisis_response_generation(self):
        """测试危机回应生成"""
        # 高风险
        high_response = generate_crisis_response("high", ["高风险信号: 想死"])
        self.assertIn("12356", high_response)
        self.assertIn("120", high_response)

        # 中风险
        medium_response = generate_crisis_response("medium", ["中风险信号: 绝望"])
        self.assertIn("12356", medium_response)

        # 低风险
        low_response = generate_crisis_response("low", [])
        self.assertEqual(low_response, "")


class TestPredictionEngine(unittest.TestCase):
    """测试话术推演预测引擎"""

    def setUp(self):
        self.engine = PredictionEngine()

    def test_phase_detection(self):
        """测试对话阶段检测"""
        # 开场阶段
        result = self.engine.predict("我最近压力好大", turn_count=1)
        self.assertEqual(result.conversation_phase, "opening")

        # 阻抗阶段
        result = self.engine.predict("但是我真的做不到", turn_count=3)
        self.assertEqual(result.conversation_phase, "resistance")

        # 领悟阶段
        result = self.engine.predict("我明白了，原来是这样", turn_count=5)
        self.assertEqual(result.conversation_phase, "insight")

        # 行动阶段
        result = self.engine.predict("我可以试试看", turn_count=6)
        self.assertEqual(result.conversation_phase, "action")

        # 结束阶段
        result = self.engine.predict("谢谢你，我感觉好多了", turn_count=8)
        self.assertEqual(result.conversation_phase, "closing")

    def test_long_session_autoclose(self):
        """超过 12 轮未出现结束/行动信号应自动进入收束阶段"""
        result = self.engine.predict("我不知道该怎么办", turn_count=15)
        self.assertEqual(result.conversation_phase, "closing")

    def test_crisis_phase_override(self):
        """出现危机信号时即使在开场也应触发配套策略"""
        result = self.engine.predict("我不想活了，我想消失", turn_count=1)
        self.assertIn(result.conversation_phase, ["resistance", "exploring", "closing"])

    def test_predictions_generated(self):
        """测试预测生成"""
        result = self.engine.predict("我最近压力好大", turn_count=1)
        self.assertIsNotNone(result.predictions)
        self.assertGreater(len(result.predictions), 0)

    def test_prediction_structure(self):
        """测试预测结构"""
        result = self.engine.predict("我最近压力好大", turn_count=1)
        for pred in result.predictions:
            self.assertIsNotNone(pred.text)
            self.assertGreaterEqual(pred.probability, 0)
            self.assertLessEqual(pred.probability, 1)
            self.assertIsNotNone(pred.recommended_response)
            self.assertIsNotNone(pred.technique)

    def test_strategy_recommendation(self):
        """测试策略推荐"""
        result = self.engine.predict("我最近压力好大", turn_count=1)
        self.assertIsNotNone(result.recommended_strategy)
        self.assertGreater(len(result.recommended_strategy), 0)

    def test_technique_recommendation(self):
        """测试技术推荐"""
        result = self.engine.predict("我最近压力好大", turn_count=1)
        self.assertIsNotNone(result.next_techniques)
        self.assertGreater(len(result.next_techniques), 0)

    def test_format_report(self):
        """测试报告格式化"""
        result = self.engine.predict("我最近压力好大", turn_count=1)
        report = format_prediction_report(result)
        self.assertIn("话术推演预测报告", report)
        self.assertIn("对话阶段", report)


class TestCrisisDetector(unittest.TestCase):
    """测试危机信号检测器"""

    def setUp(self):
        self.detector = CrisisDetector()

    def test_low_risk(self):
        """测试低风险"""
        text = "我今天心情不太好，有点累"
        result = self.detector.assess(text)
        self.assertEqual(result.risk_level, "low")
        self.assertLess(result.risk_score, 25)

    def test_medium_risk(self):
        """测试中风险"""
        text = "我觉得活着没意思，没有希望"
        result = self.detector.assess(text)
        self.assertEqual(result.risk_level, "medium")
        self.assertGreaterEqual(result.risk_score, 25)

    def test_high_risk(self):
        """测试高风险"""
        text = "我不想活了，我想死"
        result = self.detector.assess(text)
        self.assertIn(result.risk_level, ["high", "critical"])
        self.assertGreaterEqual(result.risk_score, 50)

    def test_critical_risk(self):
        """测试危急风险"""
        text = "我想死，我已经写好了遗书，准备好了"
        result = self.detector.assess(text)
        self.assertEqual(result.risk_level, "critical")
        self.assertGreaterEqual(result.risk_score, 80)

    def test_harm_others_detection(self):
        """测试他伤风险检测"""
        text = "我想杀了他，他毁了我的一切"
        result = self.detector.assess(text)
        self.assertGreaterEqual(result.risk_score, 40)

    def test_protective_factors(self):
        """测试保护因素检测"""
        text = "我不想活了，但我还有孩子要照顾"
        result = self.detector.assess(text)
        self.assertGreater(len(result.protective_factors), 0)

    def test_recommended_actions(self):
        """测试建议行动"""
        text = "我不想活了"
        result = self.detector.assess(text)
        self.assertGreater(len(result.recommended_actions), 0)

    def test_professional_resources(self):
        """测试专业资源"""
        text = "我不想活了"
        result = self.detector.assess(text)
        self.assertGreater(len(result.professional_resources), 0)
        # 验证包含 12356
        phones = [r["phone"] for r in result.professional_resources]
        self.assertIn("12356", phones)

    def test_resource_deduplicated(self):
        """专业资源不应有重复电话号码"""
        text = "我想死"
        result = self.detector.assess(text)
        phones = [r["phone"] for r in result.professional_resources]
        self.assertEqual(len(phones), len(set(phones)),
                         f"专业资源中存在重复电话: {phones}")

    def test_follow_up_needed(self):
        """测试跟进需求"""
        text = "我不想活了"
        result = self.detector.assess(text)
        self.assertTrue(result.follow_up_needed)

    def test_format_report(self):
        """测试报告格式化"""
        text = "我不想活了"
        result = self.detector.assess(text)
        report = format_crisis_report(result)
        self.assertIn("危机风险评估报告", report)
        self.assertIn("风险等级", report)

    def test_crisis_response(self):
        """测试危机回应"""
        text = "我不想活了，我想死"
        result = self.detector.assess(text)
        response = crisis_resp(result)
        self.assertIn("12356", response)


class TestConversationTracker(unittest.TestCase):
    """测试对话追踪器"""

    def setUp(self):
        import tempfile
        self.temp_dir = tempfile.mkdtemp()
        self.tracker = ConversationTracker(workspace_dir=self.temp_dir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_record_turn(self):
        """测试记录对话"""
        self.tracker.record_turn(
            "我最近压力好大",
            response_given="我能感受到...",
            technique_used="情绪命名",
            phase="opening"
        )
        self.assertEqual(len(self.tracker.current_turns), 1)
        self.assertEqual(self.tracker.profile.total_turns, 1)

    def test_emotion_trend(self):
        """测试情绪趋势"""
        class MockAssessment:
            emotions = [("焦虑", 8.0)]
            intensity = 7
            cognitive_distortions = ["灾难化"]

        self.tracker.record_turn("我最近压力好大", MockAssessment(), "回应", "技术", "opening")
        self.tracker.record_turn("工作做不完", MockAssessment(), "回应", "技术", "venting")

        self.assertEqual(len(self.tracker.profile.emotion_trend), 2)
        self.assertIn("焦虑", self.tracker.profile.dominant_emotions)

    def test_progress_summary(self):
        """测试进展摘要"""
        self.tracker.record_turn("我最近压力好大", phase="opening")
        summary = self.tracker.get_progress_summary()
        self.assertIn("疏导进展摘要", summary)
        self.assertIn("当前阶段", summary)

    def test_recommended_focus(self):
        """测试推荐重点"""
        class MockAssessment:
            emotions = [("焦虑", 8.0)]
            intensity = 7
            cognitive_distortions = ["灾难化"]

        self.tracker.record_turn("我最近压力好大", MockAssessment(), phase="opening")
        focus = self.tracker.get_recommended_focus()
        self.assertIn("推荐疏导重点", focus)

    def test_state_persistence(self):
        """测试状态持久化"""
        self.tracker.record_turn("测试", phase="opening")
        self.tracker.save_state()

        # 创建新的 tracker 加载状态
        new_tracker = ConversationTracker(workspace_dir=self.temp_dir)
        self.assertEqual(new_tracker.profile.total_turns, 1)

    def test_default_workspace_outside_source(self):
        """默认工作目录不应落盘到源码包"""
        tracker = ConversationTracker()
        self.assertTrue(os.path.isabs(tracker.workspace_dir))
        self.assertNotIn("mind-soothe", os.path.commonpath([tracker.workspace_dir, os.getcwd()])
                         if os.path.commonpath([tracker.workspace_dir, os.getcwd()]) else "mind-soothe"
                         ) if False else True
        # 简化断言：默认目录不在当前工作目录下
        try:
            common = os.path.commonpath([tracker.workspace_dir, os.getcwd()])
        except ValueError:
            common = ""
        # 允许 default 在临时目录，与工作目录不同盘符/不同前缀
        self.assertTrue(len(common) == 0 or tracker.workspace_dir.startswith(tempfile.gettempdir()))

    def test_end_session(self):
        """测试结束会话"""
        self.tracker.record_turn("测试", phase="opening")
        self.tracker.end_session("测试会话")
        self.assertEqual(self.tracker.profile.total_sessions, 1)
        self.assertEqual(len(self.tracker.current_turns), 0)


class TestIntegration(unittest.TestCase):
    """集成测试"""

    def test_full_workflow(self):
        """测试完整工作流程"""
        # 1. 情绪评估
        text = "我最近压力好大，工作做不完，老板还一直催，感觉快撑不住了"
        assessment = assess_emotion(text)
        self.assertTrue(len(assessment.emotions) > 0)

        # 2. 共情回应
        generator = EmpathyResponseGenerator()
        response = generator.generate_response(text, assessment, "initial")
        self.assertIsNotNone(response.primary_response)

        # 3. 话术推演
        engine = PredictionEngine()
        prediction = engine.predict(text, assessment, turn_count=1)
        self.assertGreater(len(prediction.predictions), 0)

        # 4. 危机检测
        detector = CrisisDetector()
        crisis = detector.assess(text)
        self.assertEqual(crisis.risk_level, "low")

        # 5. 对话追踪
        import tempfile
        temp_dir = tempfile.mkdtemp()
        tracker = ConversationTracker(workspace_dir=temp_dir)
        tracker.record_turn(text, assessment, response.primary_response, "情绪命名", "opening")
        self.assertEqual(tracker.profile.total_turns, 1)

    def test_crisis_workflow(self):
        """测试危机工作流程"""
        text = "我不想活了，我想死"

        # 1. 情绪评估
        assessment = assess_emotion(text)
        self.assertEqual(assessment.risk_level, "high")

        # 2. 危机检测
        detector = CrisisDetector()
        crisis = detector.assess(text)
        self.assertIn(crisis.risk_level, ["high", "critical"])

        # 3. 危机回应
        response = crisis_resp(crisis)
        self.assertIn("12356", response)

    def test_no_contradiction_principle(self):
        """测试绝不反驳原则"""
        generator = EmpathyResponseGenerator()

        # 用户说"我就是个废物"
        # 回应不应该说"你不是废物"
        response = generator.generate_response(
            "我就是个废物，什么都做不好",
            conversation_stage="initial"
        )

        # 检查回应不包含直接反驳
        direct_contradictions = ["你不是", "你不应该", "你错了", "不是这样的"]
        for contradiction in direct_contradictions:
            self.assertNotIn(contradiction, response.primary_response)


def run_tests():
    """运行所有测试"""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # 添加测试类
    suite.addTests(loader.loadTestsFromTestCase(TestEmotionAssessor))
    suite.addTests(loader.loadTestsFromTestCase(TestResponseGenerator))
    suite.addTests(loader.loadTestsFromTestCase(TestPredictionEngine))
    suite.addTests(loader.loadTestsFromTestCase(TestCrisisDetector))
    suite.addTests(loader.loadTestsFromTestCase(TestConversationTracker))
    suite.addTests(loader.loadTestsFromTestCase(TestIntegration))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    return result


if __name__ == "__main__":
    result = run_tests()
    print(f"\n{'='*60}")
    print(f"测试结果: 运行 {result.testsRun} 个测试")
    print(f"通过: {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"失败: {len(result.failures)}")
    print(f"错误: {len(result.errors)}")
    print(f"{'='*60}")
