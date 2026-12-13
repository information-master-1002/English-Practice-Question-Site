import time
import streamlit as st
from google import genai
from pydantic import BaseModel, Field

# ==========================================
# 1. 定義會考試題結構 (支援單題與多題題組)
# ==========================================
class SingleQuestion(BaseModel):
    question_number: int = Field(description="題號，從 1 開始")
    question_text: str = Field(description="題幹（若是克漏字可寫空格編號如 (1)，單題則為完整情境句或對話）")
    options: list[str] = Field(description="4個選項，請包含 (A) (B) (C) (D) 前綴，例如 '(A) took'")
    correct_answer: str = Field(description="正確答案，必須與 options 裡的其中一項文字完全一模一樣")
    explanation: str = Field(description="繁體中文詳細解析：包含題目中譯、核心文法/單字考點，以及為何其他選項錯誤")

class ExamSet(BaseModel):
    passage: str = Field(description="題組文章內容（克漏字請在文中標示 (1) (2) 等空格；若是『單題測驗』模式則留空字串 ''）")
    passage_translation: str = Field(description="文章的繁體中文翻譯（若是『單題測驗』模式則留空字串 ''）")
    questions: list[SingleQuestion] = Field(description="試題列表（單題模式出 1 題；克漏字或閱讀測驗出 2~3 題）")

# ==========================================
# 2. 初始化網頁與 Session State
# ==========================================
st.set_page_config(page_title="國中會考英文刷題", page_icon="📚", layout="centered")
st.title("📚 國中會考英文刷題系統")

if "exam_data" not in st.session_state:
    st.session_state.exam_data = None
if "submitted" not in st.session_state:
    st.session_state.submitted = False
if "user_answers" not in st.session_state:
    st.session_state.user_answers = {}
if "asked_history" not in st.session_state:
    st.session_state.asked_history = []
if "stats" not in st.session_state:
    st.session_state.stats = {"total": 0, "correct": 0}
if "wrong_book" not in st.session_state:
    st.session_state.wrong_book = []

# ==========================================
# 3. 側邊欄：出題設定與刷題戰績
# ==========================================
with st.sidebar:
    st.header("⚙️ 題目設定")
    
    # 自動讀取 API Key
    if "GEMINI_API_KEY" in st.secrets:
        api_key = st.secrets["GEMINI_API_KEY"]
        st.success("✅ 已自動載入 API Key")
    else:
        api_key = st.text_input("輸入 Gemini API Key", type="password")

    question_type = st.selectbox(
        "選擇題型",
        [
            "單題（字彙與文法情境）",
            "題組：克漏字測驗（短文挖空）",
            "題組：閱讀理解（素養長文）"
        ]
    )

    focus_area = st.selectbox(
        "選擇重點範圍",
        [
            "🎲 綜合隨機",
            "生活情境單字與片語",
            "動詞時態（現在完成式 / 過去進行式等）",
            "被動語態與使役/感官動詞",
            "關係代名詞與名詞子句",
            "連接詞與假設/條件句（if / although）",
            "比較級與最高級"
        ]
    )

    target_level = st.radio(
        "目標等級難度",
        ["基礎穩固", "精熟挑戰"],
        horizontal=True
    )

    generate_btn = st.button("🚀 開始出題", type="primary", use_container_width=True)

    st.divider()
    # 刷題統計看板
    st.subheader("📊 本次刷題戰績")
    total = st.session_state.stats["total"]
    correct = st.session_state.stats["correct"]
    acc = round((correct / total * 100), 1) if total > 0 else 0.0
    
    col1, col2, col3 = st.columns(3)
    col1.metric("已做題數", f"{total} 題")
    col2.metric("答對題數", f"{correct} 題")
    col3.metric("正確率", f"{acc}%")

    if st.button("🔄 重置戰績與出題紀錄", use_container_width=True):
        st.session_state.stats = {"total": 0, "correct": 0}
        st.session_state.asked_history = []
        st.session_state.wrong_book = []
        st.session_state.exam_data = None
        st.rerun()

# ==========================================
# 4. 呼叫 Gemini 生成會考試題
# ==========================================
if generate_btn:
    if not api_key:
        st.error("請先設定或輸入 Gemini API Key！")
    else:
        with st.spinner("📝 正在生成會考試題..."):
            try:
                client = genai.Client(api_key=api_key)
                
                # 整理防重複歷史
                history_prompt = ""
                if st.session_state.asked_history:
                    recent = "\n".join(f"- {h}" for h in st.session_state.asked_history[-10:])
                    history_prompt = f"\n【避免重複】請勿重複以下已考過的情境或文章主題：\n{recent}"

                # 根據不同會考題型組合專屬命題指令
                if "單題" in question_type:
                    type_instruction = (
                        "請出一道『國中會考英文第一部分：單題』。"
                        "題幹必須具備自然、道地的美式生活情境（例如雙人對話 A/B 或完整生活敘述），"
                        "字彙難度嚴格控制在教育部國中基本 1200～2000 字範圍內，但選項設計需具備會考等級的誘答力。"
                        "passage 與 passage_translation 請填寫空字串 ''，questions 列表只需包含 1 題。"
                    )
                elif "克漏字" in question_type:
                    type_instruction = (
                        "請出一組『國中會考英文第二部分：克漏字題組』。"
                        "請撰寫一篇約 130～170 字、貼近青少年生活、文化或科普常識的英文短文，並在文中設計 3 個空格，依序標示為 (1)、(2)、(3)。"
                        "questions 列表請包含這 3 題，兼顧上下文語意轉折、時態一致性與片語搭配。"
                    )
                else:
                    type_instruction = (
                        "請出一組『國中會考英文第二部分：素養閱讀理解題組』。"
                        "請撰寫一篇約 180～240 字的實用閱讀文本（例如：活動海報公告、網路留言討論串、新聞短訊、環保或科技新知）。"
                        "questions 列表請設計 3 題，包含：1題細節查找題、1題推論或作者態度題、1題主旨或標題題。"
                    )

                prompt = f"""
                你是一位擁有 15 年經驗的台灣「國中教育會考（CAP）」英文科命題與審題教師。
                請依照以下規格出題：
                - 題型：{type_instruction}
                - 考點方向：{focus_area}
                - 難度設定：{target_level}
                - 選項格式：4 個選項開頭請務必加上 (A) 、(B) 、(C) 、(D) ，且只有一個最佳正解。
                - 解析要求：請用台灣國中生容易理解的繁體中文撰寫解析，清楚點出關鍵字詞與文法規則。
                {history_prompt}
                """
                candidate_models = [
                    "gemini-3.5-flash-lite",
                    "gemini-3-flash-preview",
                    "gemini-2.5-flash-lite",
                ]

                response = None
                last_error = None

                for model_name in candidate_models:
                    # 每個模型最多嘗試 2 次
                    for attempt in range(2):
                        try:
                            response = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config={
                                    "response_mime_type": "application/json",
                                    "response_schema": ExamSet,
                                    "temperature": 1.0,
                                },
                            )
                            break  # 成功就跳出重試迴圈
                        except Exception as err:
                            last_error = err
                            err_str = str(err)
                            # 若為 503 塞車或 429 暫時限流，等 2 秒後重試或換下一個模型
                            if "503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str:
                                time.sleep(2)
                                continue
                            else:
                                # 若是 404 模型不存在等其他錯誤，直接換下一個模型試試
                                break
                    if response is not None:
                        break

                if response is None:
                    raise last_error

                exam = response.parsed
                st.session_state.exam_data = exam
                st.session_state.submitted = False
                st.session_state.user_answers = {}

                # 記錄主題避免下次重複
                summary_key = exam.passage[:40] if exam.passage else exam.questions[0].question_text[:40]
                st.session_state.asked_history.append(summary_key)

            except Exception as e:
                st.error(f"出題發生錯誤：{e}")

# ==========================================
# 5. 顯示試題與作答介面
# ==========================================
if st.session_state.exam_data:
    exam = st.session_state.exam_data

    # 若為題組，先顯示英文文章卡片
    if exam.passage.strip():
        st.subheader("📖 閱讀文本")
        st.info(exam.passage)

    # 作答表單
    with st.form("cap_exam_form"):
        for q in exam.questions:
            st.markdown(f"**第 {q.question_number} 題：** {q.question_text}")
            st.radio(
                label=f"選擇第 {q.question_number} 題答案",
                options=q.options,
                index=None,
                key=f"radio_q_{q.question_number}",
                label_visibility="collapsed"
            )
            st.write("")

        submit_btn = st.form_submit_button("✅ 交卷批改", type="primary", use_container_width=True)

        if submit_btn:
            # 檢查是否每題都已作答
            unanswered = [
                q.question_number for q in exam.questions
                if st.session_state.get(f"radio_q_{q.question_number}") is None
            ]
            if unanswered:
                st.warning(f"還有第 {', '.join(map(str, unanswered))} 題尚未作答喔！")
            else:
                # 首次交卷時更新統計數據與錯題本
                if not st.session_state.submitted:
                    for q in exam.questions:
                        chosen = st.session_state.get(f"radio_q_{q.question_number}")
                        st.session_state.user_answers[q.question_number] = chosen
                        st.session_state.stats["total"] += 1
                        if chosen == q.correct_answer:
                            st.session_state.stats["correct"] += 1
                        else:
                            st.session_state.wrong_book.append({
                                "passage": exam.passage,
                                "question": q.question_text,
                                "your_answer": chosen,
                                "correct_answer": q.correct_answer,
                                "explanation": q.explanation
                            })
                st.session_state.submitted = True
                st.rerun()

    # ==========================================
    # 6. 批改結果與詳解區
    # ==========================================
    if st.session_state.submitted:
        st.divider()
        st.subheader("📝 答案與詳解")

        if exam.passage_translation.strip():
            with st.expander("🀄 查看文章中文翻譯"):
                st.write(exam.passage_translation)

        for q in exam.questions:
            user_ans = st.session_state.user_answers.get(q.question_number)
            if user_ans == q.correct_answer:
                st.success(f"**第 {q.question_number} 題：答對了！** 正確答案為 **{q.correct_answer}**")
            else:
                st.error(f"**第 {q.question_number} 題：答錯了！** 你的答案：{user_ans} ｜ 正確答案：**{q.correct_answer}**")

            with st.expander(f"💡 第 {q.question_number} 題詳細解析", expanded=(user_ans != q.correct_answer)):
                st.write(q.explanation)

else:
    st.info("👈 請在左側（手機請點左上角 `>`）選擇「會考題型」與「重點範圍」，點擊 **「🚀 開始出題」** 即可開始練習！")

# ==========================================
# 7. 錯題本複習專區
# ==========================================
if st.session_state.wrong_book:
    st.divider()
    with st.expander(f"📕 我的本次錯題本（共 {len(st.session_state.wrong_book)} 題）"):
        for idx, item in enumerate(st.session_state.wrong_book, 1):
            st.markdown(f"**錯題 {idx}：** {item['question']}")
            if item["passage"]:
                st.caption(f"（出自題組：{item['passage'][:60]}...）")
            st.write(f"❌ 你的作答：{item['your_answer']}　｜　✅ 正解：**{item['correct_answer']}**")
