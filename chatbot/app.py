
import streamlit as st
import pandas as pd
import calculations

st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon="🌙",
    layout="centered"
)

# -------------------------------
# CHATGPT-STYLE DESIGN
# -------------------------------

st.markdown("""

<style>
    .stApp {
        background: linear-gradient(135deg, #f5f7ff, #eef0ff);
    }

    .block-container {
        max-width: 850px;
        padding-top: 2rem;
        padding-bottom: 5rem;
    }

    header {
        visibility: hidden;
    }

    h1 {
        color: #29245c !important;
        font-weight: 700 !important;
    }

    [data-testid="stCaptionContainer"] {
        color: #77739b;
    }

    .welcome {
        text-align: center;
        margin-top: 100px;
    }

    .welcome h2 {
        color: #30286d;
        font-size: 29px;
        font-weight: 700;
    }

    .welcome p {
        color: #77739b;
    }

    [data-testid="stChatMessage"] {
        border-radius: 16px;
        padding: 14px;
        border: 1px solid #e3e1f5;
        background: #ffffff;
        margin-bottom: 14px;
    }

    [data-testid="stChatMessage"]:has(
        [data-testid="chatAvatarIcon-user"]
    ) {
        background: #eeebff;
    }

    [data-testid="stChatMessage"]:has(
        [data-testid="chatAvatarIcon-assistant"]
    ) {
        background: #ffffff;
    }

    [data-testid="stForm"] {
        background: #ffffff;
        border: 1px solid #dedaf5;
        border-radius: 18px;
        padding: 12px 14px;
        box-shadow: 0 5px 20px rgba(55, 43, 120, 0.08);
    }

    [data-testid="stForm"] [data-baseweb="select"] > div {
        min-height: 48px;
        border: 1px solid #d9d4f2;
        border-radius: 12px;
        background: #faf9ff;
    }

    [data-testid="stForm"] [data-testid="stFormSubmitButton"] {
        display: flex;
        align-items: center;
        justify-content: center;
        padding-top: 0;
    }

    [data-testid="stForm"] [data-testid="stFormSubmitButton"] button {
        width: 48px;
        height: 48px;
        min-height: 48px;
        border-radius: 50%;
        background: #6554d9;
        color: white;
        border: none;
        font-size: 21px;
        padding: 0;
        margin: 0;
        transition: 0.2s ease;
    }

    [data-testid="stForm"] [data-testid="stFormSubmitButton"] button:hover {
        background: #4938b5;
        transform: scale(1.05);
    }

    [data-testid="stForm"] label {
        color: #39316f;
        font-weight: 600;
    }

    hr {
        border-color: #dedaf5;
    }
</style>

""", unsafe_allow_html=True)

# -------------------------------
# 12 BUSINESS QUESTIONS
# -------------------------------

questions = {
    1: "How many delivered orders are there after cleaning?",
    2: "What is the net GMV by city since launch?",
    3: "What share of orders are night orders?",
    4: "What is the average order value of night and day orders?",
    5: "What is the on-time percentage for night and day orders?",
    6: "What is the contribution margin per order for night and day?",
    7: "Which city has the most negative night contribution margin?",
    8: "What is the night repeat rate?",
    9: "What is the refund rate for night and day orders?",
    10: "How many duplicate order rows were removed?",
    11: "How many raw rows have UTC timestamps?",
    12: "What is the free-delivery experiment result and percentage lift?"
}

# -------------------------------
# ANSWERS
# -------------------------------

def get_answer(number):

    a = calculations.answers

    if number == 1:
        return f"Clean delivered orders: **{a[1]:,}**"

    elif number == 2:
        return "**Net GMV by city (₹):**\n\n" + a[2].round(2).to_string()

    elif number == 3:
        return f"Night order share: **{a[3]:.2f}%**"

    elif number == 4:
        return "**Average order value (₹):**\n\n" + a[4].round(2).to_string()

    elif number == 5:
        return "**On-time delivery (%):**\n\n" + a[5].round(2).to_string()

    elif number == 6:
        return "**Contribution margin per order (₹):**\n\n" + pd.Series(a[6]).round(2).to_string()

    elif number == 7:
        result = pd.Series(a[7]).round(2)
        return (
            f"Lowest night margin: **{result.idxmin()} "
            f"(₹{result.min():.2f} per order)**\n\n"
            + result.to_string()
        )

    elif number == 8:
        return f"Night repeat rate: **{a[8]:.2f}%**"

    elif number == 9:
        return "**Refund rate (%):**\n\n" + a[9].round(2).to_string()

    elif number == 10:
        return f"Duplicate/non-test rows removed: **{a[10]:,}**"

    elif number == 11:
        return f"Raw UTC timestamp rows: **{a[11]:,}**"

    elif number == 12:
        return (
            "**Experiment results:**\n\n"
            + a[12].round(4).to_string()
            + f"\n\nPercentage lift: **{a['12_lift']:.2f}%**"
        )


# -------------------------------
# CHAT HISTORY
# -------------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []

st.title("🌙 Zippto Night Owl")
st.caption("Business Data Assistant")

# Display welcome only for new conversations
if not st.session_state.messages:
    st.markdown("""
        <div class="welcome">
            <h2>What would you like to know?</h2>
        </div>
    """, unsafe_allow_html=True)

# Display previous messages
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])



# -------------------------------
# BOTTOM QUESTION SELECTOR
# -------------------------------

with st.form("question_form", clear_on_submit=False):

    col1, col2 = st.columns(
        [12, 1],
        vertical_alignment="bottom",
        gap="small"
    )

    with col1:
        selected_question = st.selectbox(
            "Select a business question",
            options=list(questions.keys()),
            format_func=lambda x: f"Q{x}. {questions[x]}",
            index=None,
            placeholder="Choose one of the 12 questions...",
            label_visibility="collapsed"
        )

    with col2:
        send = st.form_submit_button("↑")

    if send:
        if selected_question is None:
            st.warning("Please select a question first.")
        else:
            question = questions[selected_question]
            answer = get_answer(selected_question)

            st.session_state.messages.append({
                "role": "user",
                "content": question
            })

            st.session_state.messages.append({
                "role": "assistant",
                "content": answer
            })

            st.rerun()
