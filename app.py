import json
from privacy_checks import contains_identifier
from pathlib import Path
import streamlit as st
from datetime import date, datetime
from database import (
    initialize_database,
    migrate_legacy_content,
    purge_expired_chats,
    create_chat,
    list_chats,
    get_chat,
    add_message,
    update_chat_title,
    delete_chat,
)
from ai_assessment import generate_medical_information
from usage_limits import initialize_usage, usage_today, reserve_request, USER_DAILY_LIMIT, GLOBAL_DAILY_LIMIT, MAX_INPUT_CHARS

# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

LOGO = str(Path(__file__).parent / 'assets' / 'logo.svg')

st.set_page_config(
    page_title="Medical AI Assessment",
    page_icon=LOGO,
    layout="wide",
)

try:
    initialize_database()
    migrate_legacy_content()
except Exception:
    st.error('Database encryption setup or access failed. Check the private encryption configuration.')
    st.stop()
purge_expired_chats()
initialize_usage()

# --------------------------------------------------
# STYLING
# --------------------------------------------------

st.markdown(
    """
    <style>
  
/* Main page */
.stApp {
    color: var(--text-color);
}

.block-container {
    padding-top: 4.5rem;
    padding-bottom: 1rem;
    max-width: 1180px;
}

/* Avoid browser scroll anchoring when the pinned composer mounts. */
[data-testid="stMain"], [data-testid="stMainBlockContainer"] {
    overflow-anchor: none;
}

/* Glass-style buttons */
.stButton > button {
    background: rgba(120, 150, 170, 0.10) !important;
    color: var(--text-color) !important;
    border: 1px solid rgba(150, 180, 200, 0.25) !important;
    border-radius: 12px !important;
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    box-shadow: 0 4px 15px rgba(0, 0, 0, 0.08);
    transition: all 0.25s ease;
}

.stButton > button:hover {
    border-color: var(--primary-color) !important;
    background: rgba(85, 184, 199, 0.15) !important;
    transform: translateY(-2px);
    box-shadow: 0 7px 20px rgba(0, 0, 0, 0.12);
}

/* Dashboard hero */
.hero-panel {
    border: 1px solid rgba(150, 180, 200, 0.2);
    border-radius: 22px;
    padding: 30px;
    background: linear-gradient(
        135deg,
        rgba(85, 184, 199, 0.16),
        rgba(100, 130, 180, 0.08)
    );
    margin-bottom: 22px;
    color: var(--text-color);
}

.hero-title {
    color: var(--text-color);
    font-size: 2.8rem;
    font-weight: 750;
    line-height: 1.1;
}

.hero-subtitle {
    color: var(--text-color);
    opacity: 0.8;
}

/* Feature cards */
.feature-card {
    background: var(--secondary-background-color);
    color: var(--text-color);
    border: 1px solid rgba(150, 180, 200, 0.2);
    border-radius: 16px;
    padding: 18px;
}

/* Google icon */
.google-g {
    font-family: Arial, sans-serif;
    font-size: 2.2rem;
    font-weight: bold;
    background: conic-gradient(
        #4285F4 0deg 90deg,
        #34A853 90deg 180deg,
        #FBBC05 180deg 250deg,
        #EA4335 250deg 310deg,
        #4285F4 310deg 360deg
    );
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
}

/* Slow greeting animation */
.login-greeting {
    opacity: 0;
    transform: translateY(12px);
    animation: greetingFade 2.5s ease-out 0.3s forwards;
    text-align: center;
    color: var(--text-color);
    padding: 12px 8px 18px;
}

@keyframes greetingFade {
    from {
        opacity: 0;
        transform: translateY(12px);
    }
    to {
        opacity: 1;
        transform: translateY(0);
    }
}

@media (prefers-reduced-motion: reduce) {
    .login-greeting {
        animation: none;
        opacity: 1;
        transform: none;
    }
}

    </style>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------
# GOOGLE AUTHENTICATION
# --------------------------------------------------

if "auth" not in st.secrets:
    st.title("Medical AI Assessment")
    st.error(
        "Google sign-in is not configured. Follow README.md to create "
        ".streamlit/secrets.toml before launching the application."
    )
    st.stop()

try:
    logged_in = st.user.is_logged_in
except Exception:
    logged_in = False

if not logged_in:
    st.image(LOGO, width=64)
    st.title("MedicAI")
    st.write("Sign in with Google to access your saved conversations.")
    st.button(
        "Sign in with Google",
        on_click=st.login,
        use_container_width=True,
        type="primary",
    )
    st.stop()

user_email = str(st.user.get("email", "")).strip().lower()
display_name = str(st.user.get("name", "User"))

if not user_email:
    st.error("Google did not provide an email address. Please sign in again.")
    st.stop()

# --------------------------------------------------
# WELCOME POPUP
# --------------------------------------------------

@st.dialog("Welcome", width="small")
def welcome_dialog():
    left, center, right = st.columns([2, 1, 2])
    with center:
        st.image(LOGO, width=64)
    st.markdown(
        """
        <div class="login-greeting">
            <h1 style="text-align:center; font-size:3rem; margin:0;">Hello!</h1>
            <h2 style="text-align:center;">Welcome to MedicAI</h2>
            <p>Start a new assessment or return to a previous conversation.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Continue", use_container_width=True, type="primary"):
        st.session_state["welcome_shown"] = True
        st.rerun()

if "welcome_shown" not in st.session_state:
    st.session_state["welcome_shown"] = True
    welcome_dialog()

# --------------------------------------------------
# SESSION STATE AND SIDEBAR
# --------------------------------------------------

if "active_chat_id" not in st.session_state:
    st.session_state["active_chat_id"] = None

with st.sidebar:
    st.image(LOGO, width=64)
    st.title("MedicAI")
    st.caption("Assessment workspace")
    usage_panel = st.empty()
    personal, total = usage_today(user_email)
    usage_panel.caption(f"Daily requests: {personal}/{USER_DAILY_LIMIT} | App: {total}/{GLOBAL_DAILY_LIMIT} (resets midnight ET)")

    if st.button("＋ New Chat", use_container_width=True, type="primary"):
        new_id = create_chat(user_email, "New assessment")
        st.session_state["active_chat_id"] = new_id
        st.rerun()

    st.divider()
    st.subheader("Previous Chats")

    for old_chat in list_chats(user_email):
        chat_id = old_chat["id"]
        label = old_chat["title"] or "Untitled assessment"
        if len(label) > 32:
            label = label[:29] + "..."
        if st.button(
            label,
            key=f"open_chat_{chat_id}",
            use_container_width=True,
        ):
            st.session_state["active_chat_id"] = chat_id
            st.rerun()

    if st.session_state.get("active_chat_id") is not None:
        if st.button("Delete current chat"):
            st.session_state["delete_pending"] = st.session_state["active_chat_id"]
        if st.session_state.get("delete_pending") == st.session_state["active_chat_id"]:
            st.warning("Permanently delete this conversation?")
            if st.button("Confirm deletion"):
                delete_chat(st.session_state["active_chat_id"], user_email)
                st.session_state["active_chat_id"] = None
                st.session_state.pop("delete_pending", None)
                st.rerun()
            if st.button("Cancel deletion"):
                st.session_state.pop("delete_pending", None)
                st.rerun()
    st.divider()
    st.caption(f"Signed in as {display_name}")
    st.caption(user_email)
    if st.button("Sign out", use_container_width=True):
        st.logout()

# --------------------------------------------------
# LOAD ACTIVE CHAT
# --------------------------------------------------

active_chat_id = st.session_state["active_chat_id"]
if active_chat_id is None:
    existing = list_chats(user_email)
    if existing:
        active_chat_id = existing[0]["id"]
    else:
        active_chat_id = create_chat(user_email, "New assessment")
    st.session_state["active_chat_id"] = active_chat_id

chat = get_chat(active_chat_id, user_email)
if chat is None:
    st.session_state["active_chat_id"] = None
    st.rerun()

# --------------------------------------------------
# MAIN PAGE AND SAFETY NOTICE
# --------------------------------------------------

st.image(LOGO, width=64)
st.title("MedicAI")
st.caption("A research-supported educational information assistant.")

st.warning(
    "Development prototype only. This is not a medical professional, "
    "diagnostic tool, or emergency service. It cannot confirm a diagnosis "
    "or recommend individualized treatment. If you think someone may be "
    "experiencing an emergency, contact local emergency services."
)

# --------------------------------------------------
# DISPLAY SAVED CONVERSATION
# --------------------------------------------------

for message in chat["messages"]:
    role = message["role"]
    content = message["content"]
    message_type = message["message_type"]

    if message_type == "assessment":
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {}

        with st.chat_message("user"):
            st.markdown("**Submitted patient assessment**")
            st.write("**Fictional age:**", data.get("age", "Not provided"))
            st.write("**Symptoms:**", data.get("symptoms", "Not provided"))
            st.write("**First Appearance of Symptoms:**", data.get("symptom_start_date", "Not provided"))
            st.write("**Symptom Duration:**", data.get("symptom_duration", "Not provided"))
            st.write("**Frequency:**", data.get("symptom_frequency", "Not provided"))
            st.write("**Symptom Progression:**", data.get("symptom_progression", "Not provided"))
            st.write("**Additional Information:**", data.get("additional_information") or "None provided")
    elif role == "user":
        with st.chat_message("user"):
            st.markdown(content)
    elif role == "assistant":
        with st.chat_message("assistant", avatar=LOGO):
            st.markdown(content)

# --------------------------------------------------
# PATIENT QUESTIONNAIRE
# --------------------------------------------------

st.divider()
st.header("Fictional case information")
st.info("Educational demo only. Use invented case details, never real patient information. Chats are deleted after 30 days of inactivity when the app runs.")

with st.container():
    st.subheader("Personal Information")

    dob = st.text_input(
    "What is the fictional case date of birth?",
    placeholder="MM/DD/YYYY",
    key=f"dob_{active_chat_id}",
)

    st.caption("Use an invented date for this demonstration.")

    st.divider()
    st.subheader("Symptoms")

    symptoms = st.text_area(
        "What symptoms are you currently experiencing?",
        placeholder=(
            "Describe your symptoms, including what you feel "
            "and which parts of your body are affected."
        ),
        key=f"symptoms_{active_chat_id}",
    )

    symptom_start = st.text_input(
    "When did you first start experiencing these symptoms?",
    placeholder="MM/DD/YYYY",
    key=f"symptom_start_{active_chat_id}",
)

    duration = st.selectbox(
        "How long have you been experiencing these symptoms?",
        [
            "Select a duration", "Less than 24 hours", "1–3 days",
            "4–7 days", "1–2 weeks", "2–4 weeks", "1–2 months",
            "2–3 months", "3–6 months", "6–12 months",
            "1–2 years", "More than 2 years",
        ],
        key=f"duration_{active_chat_id}",
    )

    frequency = st.selectbox(
        "How frequently do these symptoms occur?",
        [
            "Select a frequency", "Constantly", "Several times a day",
            "Once a day", "Several times a week",
            "Occasionally", "Irregularly",
        ],
        key=f"frequency_{active_chat_id}",
    )

    progression = st.selectbox(
        "How have your symptoms changed since they first appeared?",
        [
            "Select an option", "They've become worse",
            "They've become less severe",
            "They've remained relatively consistent",
            "They come and go", "Unsure",
        ],
        key=f"progression_{active_chat_id}",
    )

    st.divider()
    st.subheader("Systematic Review")
    st.caption("Select relevant body systems for the invented case.")
    systems = {}
    for label in ("Respiratory", "Cardiovascular", "Gastrointestinal", "Neurological", "Musculoskeletal", "Dermatological", "Systemic", "Urinary", "Eyes, ears, nose and throat", "Other"):
        if st.checkbox(label, key=f"system_{label}_{active_chat_id}"):
            systems[label] = st.text_area(f"Describe {label.lower()} symptoms", key=f"system_details_{label}_{active_chat_id}", max_chars=500)

    st.divider()
    st.subheader("Contextual and Environmental Factors")
    exposures = {}
    for label in ("Recent travel", "Contact with someone who was sick", "Animal or insect exposure", "Environmental changes", "Changes in daily routine", "Recent dietary changes", "Other relevant exposure"):
        if st.checkbox(label, key=f"exposure_{label}_{active_chat_id}"):
            exposures[label] = st.text_area("Provide details", key=f"exposure_details_{label}_{active_chat_id}", max_chars=500)

    st.divider()
    st.subheader("Medical History")
    st.caption("All fields are optional. Use invented case details only.")
    medical_history = {}
    for field, question in (
        ("conditions", "Do you have any pre-existing medical conditions?"),
        ("previous_illnesses", "Have you experienced any previous illnesses or undergone surgery?"),
        ("allergies", "Do you have any known allergies?"),
        ("medications", "Are you currently taking any medications?"),
        ("family_history", "Is there a family history of any medical conditions?"),
    ):
        medical_history[field] = st.text_area(question, key=f"history_{field}_{active_chat_id}", max_chars=500)

    st.divider()
    st.subheader("Additional Information")

    additional_info = st.text_area(
        "Is there anything else you think is important?",
        placeholder=(
            "Mention other relevant information, such as previous illnesses, "
            "recent changes, or other observations."
        ),
        key=f"additional_{active_chat_id}",
    )

    submitted = st.button(
        "Generate educational report",
        use_container_width=True,
        type="primary",
    )

if submitted:
    errors = []

    dob_date = None
    symptom_start_date = None

    # Validate date of birth
    try:
        dob_date = datetime.strptime(dob.strip(), "%m/%d/%Y").date()

        if dob_date < date(1900, 1, 1) or dob_date > date.today():
            errors.append("Date of birth must be between 01/01/1900 and today.")
    except ValueError:
        errors.append("Please enter your date of birth in MM/DD/YYYY format.")

    # Validate symptom start date if provided
    if symptom_start.strip():
        try:
            symptom_start_date = datetime.strptime(
                symptom_start.strip(), "%m/%d/%Y"
            ).date()

            if symptom_start_date < date(1900, 1, 1) or symptom_start_date > date.today():
                errors.append("Symptom start date must be between 01/01/1900 and today.")
        except ValueError:
            errors.append("Please enter the symptom start date in MM/DD/YYYY format.")
    all_details = "\n".join([symptoms, additional_info, *systems.values(), *exposures.values(), *medical_history.values()])
    if len(all_details) > MAX_INPUT_CHARS:
        errors.append("Combined symptom details must be 2,000 characters or fewer.")
    if contains_identifier(all_details):
        errors.append('Remove personal identifiers and use invented case details only.')
    if not symptoms.strip():
        errors.append("Please describe your symptoms.")
    if duration == "Select a duration":
        errors.append("Please select how long you have had your symptoms.")
    if frequency == "Select a frequency":
        errors.append("Please select how frequently your symptoms occur.")
    if progression == "Select an option":
        errors.append("Please describe how your symptoms have changed.")

    if errors:
        for error in errors:
            st.error(error)
    else:
        patient_data = {
            "age": date.today().year - dob_date.year - ((date.today().month, date.today().day) < (dob_date.month, dob_date.day)),
            "symptoms": symptoms.strip(),
"symptom_start_date": (
    symptom_start_date.strftime("%m/%d/%Y")
    if symptom_start_date else "Not provided"
),
            "symptom_duration": duration,
            "symptom_frequency": frequency,
            "symptom_progression": progression,
            "additional_information": additional_info.strip(),
            "systematic_review": systems,
            "environmental_factors": exposures,
            "medical_history": medical_history,
        }

        restriction = reserve_request(user_email, "assessment", json.dumps(patient_data, sort_keys=True))
        if restriction:
            st.warning(restriction)
            st.stop()
        personal, total = usage_today(user_email)
        usage_panel.caption(f"Daily requests: {personal}/{USER_DAILY_LIMIT} | App: {total}/{GLOBAL_DAILY_LIMIT} (resets midnight ET)")
        add_message(
            active_chat_id,
            user_email,
            "user",
            json.dumps(patient_data),
            "assessment",
        )

        if chat["title"] == "New assessment":
            title = symptoms.strip().replace("\n", " ")
            update_chat_title(active_chat_id, user_email, title[:60])

        safe_case = {k: v for k, v in patient_data.items() if k != "date_of_birth"}
        with st.spinner("Researching educational information..."):
            try:
                answer = generate_medical_information([{
                    "role": "user",
                    "content": "Explain general medical concepts for this fictional case, not a diagnosis: " + json.dumps(safe_case)
                }], assessment_mode=True)
                add_message(active_chat_id, user_email, "assistant", answer, "text")
            except Exception as error:
                import logging
                logging.getLogger(__name__).error(
                    "Report generation failed: type=%s status=%s",
                    type(error).__name__,
                    getattr(error, "status_code", None),
                )
                st.error("Report generation failed. You can retry through the chat.")
                st.stop()
        st.rerun()

# --------------------------------------------------
# AI CHAT WITH LIVE WEB SEARCH
# --------------------------------------------------

st.divider()
st.header("Ask the Medical Information Assistant")
st.warning("MedicAI is not clinically validated. Verify information using the linked sources and consult a qualified healthcare professional. For emergencies, contact local emergency services.")
st.caption(
    "Ask a general question about symptoms, medical terminology, or "
    "health information. The assistant searches a restricted set of "
    "recognized health-information sources and displays citations."
)

prompt = st.chat_input("Ask a health-information question...", max_chars=MAX_INPUT_CHARS)

if prompt:
    if contains_identifier(prompt):
        st.warning('Remove personal identifiers before submitting.')
        st.stop()
    if len(prompt) > MAX_INPUT_CHARS:
        st.warning("Message exceeds 2,000 characters.")
        st.stop()
    restriction = reserve_request(user_email, "chat", prompt)
    if restriction:
        st.warning(restriction)
        st.stop()
    personal, total = usage_today(user_email)
    usage_panel.caption(f"Daily requests: {personal}/{USER_DAILY_LIMIT} | App: {total}/{GLOBAL_DAILY_LIMIT} (resets midnight ET)")
    add_message(active_chat_id, user_email, "user", prompt, "text")

    # Reload the chat after saving the latest user message.
    latest_chat = get_chat(active_chat_id, user_email)
    all_messages = latest_chat["messages"]
    cases = [item for item in all_messages if item["message_type"] == "assessment"]
    recent_messages = cases[-1:] + [item for item in all_messages if item["message_type"] == "text"][-6:]

    history = []
    for item in recent_messages:
        if item["message_type"] == "assessment":
            try:
                assessment = json.loads(item["content"])
            except json.JSONDecodeError:
                continue

            # Do not send the exact date of birth to the AI service.
            safe_assessment = {
                key: value
                for key, value in assessment.items()
                if key != "date_of_birth"
            }
            history.append({
                "role": "user",
                "content": "Questionnaire information (date of birth excluded): "
                           + json.dumps(safe_assessment),
            })
        elif item["message_type"] == "text":
            history.append({
                "role": item["role"],
                "content": item["content"],
            })

    with st.chat_message("assistant", avatar=LOGO):
        with st.spinner("Searching trusted health-information sources..."):
            try:
                answer = generate_medical_information(history)
                st.markdown(answer)
                add_message(
                    active_chat_id,
                    user_email,
                    "assistant",
                    answer,
                    "text",
                )
            except Exception as error:
                st.error(
                    "The assistant could not complete the web-supported response. "
                    "Check your API key, internet connection, and API billing. "
                    "No AI answer was saved."
                )
                st.caption(f"Error category: {type(error).__name__}")

