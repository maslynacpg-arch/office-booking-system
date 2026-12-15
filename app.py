import streamlit as st
import pandas as pd
from datetime import datetime
import time
import smtplib
from email.mime.text import MIMEText
import requests
import json

# 1. SETUP PAGE CONFIGURATION FIRST
st.set_page_config(page_title="Meeting Room Booking", layout="wide")

# Check if URL parameter specifies kiosk mode (e.g. app_url/?mode=kiosk)
query_params = st.query_params
is_kiosk = query_params.get("mode") == "kiosk"

# Hide Streamlit header, footer, and top padding in Kiosk mode
if is_kiosk:
    st.markdown("""
        <style>
            #MainMenu {visibility: hidden;}
            header {visibility: hidden;}
            footer {visibility: hidden;}
            .block-container {padding-top: 1rem; padding-bottom: 1rem;}
        </style>
        <script>
            setTimeout(function(){
                window.location.reload(1);
            }, 30000); // Auto-refresh every 30 seconds
        </script>
    """, unsafe_allow_html=True)

st.title("🏢 Meeting Room Schedule")

# 2. DEFINE DATABASE FUNCTION
def get_booking_data():
    try:
        base_url = st.secrets["GSHEET_URL"].split("/edit")[0]
        csv_url = f"{base_url}/export?format=csv&nocache={int(time.time())}"
        df = pd.read_csv(csv_url)
        
        if df.empty or len(df.columns) == 0:
            return pd.DataFrame(columns=["Date", "Time Slot", "Room", "Booked By", "Purpose", "Status"])
        
        df.columns = df.columns.str.strip()
        for col in df.columns:
            df[col] = df[col].astype(str).str.strip()
        return df
    except Exception:
        return pd.DataFrame(columns=["Date", "Time Slot", "Room", "Booked By", "Purpose", "Status"])

# Load data safely
df_bookings = get_booking_data()

# 3. DEFINE EMAIL SYSTEM
try:
    SENDER_EMAIL = st.secrets["EMAIL_USER"]
    SENDER_PASSWORD = st.secrets["EMAIL_PASSWORD"]
    RECIPIENT_LIST = [email.strip() for email in st.secrets["ALL_STAFF_EMAIL"].split(",")]
except KeyError:
    if not is_kiosk:
        st.error("❌ Secrets Configuration Missing in Streamlit Settings.")
        st.stop()

def send_email_alert(subject, body):
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = SENDER_EMAIL
        msg["To"] = ", ".join(RECIPIENT_LIST)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, RECIPIENT_LIST, msg.as_string())
    except Exception:
        pass

# 4. DEFINE SYSTEM CONSTANTS
rooms = ["Main Meeting Room SOM", "Meeting Room KGO", "Small Meeting Room SOM"]

time_options = []
for hour in range(8, 19):
    for minute in [0, 30]:
        if hour == 18 and minute == 30:
            break
        period = "AM" if hour < 12 else "PM"
        display_hour = hour if hour <= 12 else hour - 12
        if display_hour == 0:
            display_hour = 12
        time_options.append(f"{display_hour:02d}:{minute:02d} {period}")

today_obj = datetime.today()

def is_past_date(date_string):
    try:
        clean_date = date_string.replace("-", "/")
        if len(clean_date.split('/')[0]) == 4:
            booking_date = datetime.strptime(clean_date, "%Y/%m/%d")
        else:
            booking_date = datetime.strptime(clean_date, "%d/%m/%Y")
        return booking_date.date() < today_obj.date()
    except Exception:
        return False

def get_active_validations_df(df):
    if df.empty:
        return df.copy()
    check_board = df.copy()
    def quick_clean(d):
        d_str = str(d).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(d_str, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return d_str
    check_board["Date"] = check_board["Date"].apply(quick_clean)
    if "Room" in check_board.columns:
        check_board["Room"] = check_board["Room"].astype(str).str.strip().replace({
            "Meeting Room SOM": "Main Meeting Room SOM"
        })
    if "Status" in check_board.columns:
        check_board["Status"] = check_board["Status"].astype(str).str.strip()
    return check_board

def filter_valid_bookings(df):
    if df.empty:
        return df
    valid_mask = (
        df["Date"].notna() & (df["Date"].str.lower() != "nan") & (df["Date"].str.strip() != "") &
        df["Time Slot"].notna() & (df["Time Slot"].str.lower() != "nan") & (df["Time Slot"].str.strip() != "") &
        df["Room"].notna() & (df["Room"].str.lower() != "nan") & (df["Room"].str.strip() != "") &
        df["Booked By"].notna() & (df["Booked By"].str.lower() != "nan") & (df["Booked By"].str.strip() != "")
    )
    return df[valid_mask].copy()

# =========================================================
# IF NOT IN KIOSK MODE: SHOW FULL BOOKING INTERFACE TABS
# =========================================================
if not is_kiosk:
    tab1, tab2, tab3 = st.tabs(["📝 Reserve a Room", "❌ Cancel a Booking", "🔄 Reschedule a Booking"])

    with tab1:
        st.subheader("Visual Schedule Planner")
        selected_dates = st.date_input("1. Choose Date Range:", value=(datetime.today(), datetime.today()), key="book_date_range", format="DD/MM/YYYY")
        
        if isinstance(selected_dates, tuple) and len(selected_dates) == 2:
            start_date_obj, end_date_obj = selected_dates
        elif isinstance(selected_dates, tuple) and len(selected_dates) == 1:
            start_date_obj = selected_dates[0]
            end_date_obj = selected_dates[0]
        else:
            start_date_obj = datetime.today()
            end_date_obj = datetime.today()

        date_range_list = pd.date_range(start=start_date_obj, end=end_date_obj).strftime("%d/%m/%Y").tolist()

        st.markdown("### 📊 Interactive Daily Availability Timeline")
        cleaned_active_df = get_active_validations_df(df_bookings)
        target_date_formatted = start_date_obj.strftime("%Y-%m-%d")
        date_str = start_date_obj.strftime("%d/%m/%Y")

        for room in rooms:
            room_active = pd.DataFrame()
            if not cleaned_active_df.empty and "Status" in cleaned_active_df.columns:
                room_active = cleaned_active_df[
                    ((cleaned_active_df["Date"] == date_str) | (cleaned_active_df["Date"] == target_date_formatted)) & 
                    (cleaned_active_df["Room"] == room) & 
                    (cleaned_active_df["Status"].str.lower() == "confirmed")
                ]
            
            html_parts = [
                '<div style="margin-bottom: 25px; font-family: sans-serif;">',
                f'<div style="font-weight: bold; font-size: 16px; margin-bottom: 8px; color: #1E293B;">📍 {room}</div>',
                '<div style="display: flex; flex-wrap: wrap; gap: 6px;">'
            ]
            
            for t_slot in time_options:
                is_slot_taken = False
                booked_by_name = ""
                
                if not room_active.empty:
                    for _, b_row in room_active.iterrows():
                        try:
                            ex_start, ex_end = [part.strip() for part in b_row["Time Slot"].split("-")]
                            s_idx = time_options.index(ex_start)
                            e_idx = time_options.index(ex_end)
                            target_idx = time_options.index(t_slot)
                            
                            if s_idx <= target_idx < e_idx:
                                is_slot_taken = True
                                booked_by_name = b_row['Booked By']
                                break
                        except Exception:
                            continue
                
                if is_slot_taken:
                    bg_color = "#FCA5A5"
                    text_color = "#991B1B"
                    border_color = "#EF4444"
                    title_desc = f"Booked by {booked_by_name}"
                    status_text = f"✕ {t_slot}"
                else:
                    bg_color = "#A7F3D0"
                    text_color = "#065F46"
                    border_color = "#10B981"
                    title_desc = "Available for selection"
                    status_text = t_slot
                
                slot_style = (
                    f"flex: 1; min-width: 85px; text-align: center; padding: 10px 4px; "
                    f"border-radius: 6px; font-size: 12px; font-weight: 600; "
                    f"background-color: {bg_color}; color: {text_color}; "
                    f"border: 1px solid {border_color}; box-shadow: 0 1px 2px rgba(0,0,0,0.05);"
                )
                html_parts.append(f'<div title="{title_desc}" style="{slot_style}">{status_text}</div>')
                
            html_parts.append("</div></div>")
            st.html("".join(html_parts))

        st.markdown("---")
        st.subheader("2. Input Custom Booking Details")
        selected_room = st.radio("Choose Room Target:", rooms, key="book_room")
        
        col1, col2 = st.columns(2)
        with col1:
            start_time = st.selectbox("Select Start Time:", time_options, index=2, key="start_book")
        with col2:
            end_time = st.selectbox("Select End Time:", time_options, index=4, key="end_book")

        custom_time_slot = f"{start_time} - {end_time}"
        name = st.text_input("Your Name:", key="book_name")
        meeting_purpose = st.text_input("Meeting Purpose / Agenda:", key="book_purpose")

        if st.button("Confirm Reservation Securely", type="primary"):
            if name and meeting_purpose:
                start_idx = time_options.index(start_time)
                end_idx = time_options.index(end_time)
                
                if start_idx >= end_idx:
                    st.error("❌ Invalid Time Selection: End time must be later than the Start time.")
                else:
                    clashed_dates = []
                    clashed_info = []

                    if not df_bookings.empty and "Status" in df_bookings.columns:
                        active_validations = get_active_validations_df(df_bookings)

                        for current_date_str in date_range_list:
                            curr_date_dt = datetime.strptime(current_date_str, "%d/%m/%Y")
                            target_formatted = curr_date_dt.strftime("%Y-%m-%d")

                            existing_room_bookings = active_validations[
                                ((active_validations["Date"] == target_formatted) | (active_validations["Date"] == current_date_str)) & 
                                (active_validations["Room"] == selected_room) & 
                                (active_validations["Status"].str.lower() == "confirmed")
                            ]
                            
                            for _, row in existing_room_bookings.iterrows():
                                try:
                                    ex_start, ex_end = [part.strip() for part in row["Time Slot"].split("-")]
                                    if start_idx < time_options.index(ex_end) and end_idx > time_options.index(ex_start):
                                        clashed_dates.append(current_date_str)
                                        clashed_info.append(f"{current_date_str} ({row['Booked By']})")
                                        break
                                except Exception:
                                    continue

                    if clashed_dates:
                        st.error(f"⚠️ **Schedule Clash!** Room is occupied on: {', '.join(clashed_info)}")
                    else:
                        success_count = 0
                        for current_date_str in date_range_list:
                            payload = {
                                "Action": "Book", 
                                "Date": current_date_str, 
                                "Time_Slot": custom_time_slot, 
                                "Room": selected_room, 
                                "Booked_By": name, 
                                "Purpose": meeting_purpose
                            }
                            response = requests.post(st.secrets["SCRIPT_URL"], data=json.dumps(payload))
                            if response.status_code == 200:
                                success_count += 1

                        if success_count == len(date_range_list):
                            st.success(f"🎉 Reservation booked successfully from {start_date_obj.strftime('%d/%m/%Y')} to {end_date_obj.strftime('%d/%m/%Y')}!")
                            date_display_text = f"{start_date_obj.strftime('%d/%m/%Y')} to {end_date_obj.strftime('%d/%m/%Y')}" if len(date_range_list) > 1 else date_range_list[0]
                            subject = f"📢 Workspace Secured: {selected_room} ({date_display_text})"
                            body = (
                                f"Dear Team,\n\n"
                                f"Please note that the following workspace has been secured\n"
                                f"for an upcoming session.\n\n"
                                f"📋 Reservation Details:\n"
                                f"📍 Workspace: {selected_room}\n"
                                f"👤 Reserved By: {name}\n"
                                f"📅 Date Range: {date_display_text}\n"
                                f"⏰ Time Window: {custom_time_slot}\n"
                                f"📝 Session Agenda: {meeting_purpose}\n\n"
                                f"---\n"
                                f"This is a system-generated notification. Please do not reply directly to this email."
                            )
                            send_email_alert(subject, body)
                            st.balloons()
                            time.sleep(1.5)
                            st.rerun()
                        else:
                            st.error("Some dates failed to record in database.")
            else:
                st.warning("Please fill out all identity fields.")

    with tab2:
        st.subheader("Cancel an Existing Reservation")
        if not df_bookings.empty and "Status" in df_bookings.columns:
            active_list = df_bookings[df_bookings["Status"].str.lower() == "confirmed"].copy()
            active_list = filter_valid_bookings(active_list)
            active_list = active_list[~active_list["Date"].apply(is_past_date)]
            
            if not active_list.empty:
                active_list["Display_Text"] = active_list["Date"] + " | " + active_list["Time Slot"] + " | " + active_list["Room"] + " (" + active_list["Booked By"] + ")"
                cancel_selection = st.selectbox("Select booking to release:", active_list["Display_Text"].tolist(), key="cancel_select")
                cancel_reason = st.text_input("Reason for Cancellation:", placeholder="e.g., Postponed", key="cancel_reason")
                
                if st.button("Submit Cancellation Request", type="secondary"):
                    if cancel_reason:
                        selected_row = active_list[active_list["Display_Text"] == cancel_selection].iloc[0]
                        cancel_payload = {"Action": "Cancel", "Date": selected_row["Date"], "Time_Slot": selected_row["Time Slot"], "Room": selected_row["Room"], "Purpose": selected_row["Purpose"]}
                        response = requests.post(st.secrets["SCRIPT_URL"], data=json.dumps(cancel_payload))
                        if response.status_code == 200:
                            st.success("🎉 Cancellation fully processed!")
                            send_email_alert(f"❌ Workspace Released: {selected_row['Room']}", f"The slot {selected_row['Time Slot']} on {selected_row['Date']} was cancelled.\nReason: {cancel_reason}")
                            time.sleep(1.5)
                            st.rerun()
                    else:
                        st.warning("Please type a reason.")
            else: 
                st.info("No active upcoming bookings to release.")

    with tab3:
        st.subheader("Reschedule an Existing Booking")
        if not df_bookings.empty and "Status" in df_bookings.columns:
            resched_list = df_bookings[df_bookings["Status"].str.lower() == "confirmed"].copy()
            resched_list = filter_valid_bookings(resched_list)
            resched_list = resched_list[~resched_list["Date"].apply(is_past_date)]
            
            if not resched_list.empty:
                resched_list["Display_Text"] = resched_list["Date"] + " | " + resched_list["Time Slot"] + " | " + resched_list["Room"] + " (" + resched_list["Booked By"] + ")"
                options = resched_list["Display_Text"].tolist()
                
                selected_meeting_text = st.selectbox("1. Choose Meeting to Change:", options, key="resched_select")
                matched_rows = resched_list[resched_list["Display_Text"] == selected_meeting_text]
                
                if not matched_rows.empty:
                    selected_meeting_row = matched_rows.iloc[0]
                    
                    st.markdown("---")
                    st.markdown("### 2. Enter New Allocation Details")
                    
                    new_date = st.date_input("Choose New Date:", datetime.today(), key="resched_date", format="DD/MM/YYYY")
                    new_date_str = new_date.strftime("%d/%m/%Y")
                    new_room = st.radio("Choose New Room Target:", rooms, key="resched_room")
                    
                    r_col1, r_col2 = st.columns(2)
                    with r_col1:
                        new_start = st.selectbox("New Start Time:", time_options, index=2, key="start_resched")
                    with r_col2:
                        new_end = st.selectbox("New End Time:", time_options, index=4, key="end_resched")
                        
                    new_time_slot = f"{new_start} - {new_end}"
                    
                    if st.button("Apply Reschedule Changes", type="primary"):
                        new_start_idx = time_options.index(new_start)
                        new_end_idx = time_options.index(new_end)
                        
                        if new_start_idx >= new_end_idx:
                            st.error("❌ End time must be later than start time.")
                        else:
                            is_clashed = False
                            if not df_bookings.empty and "Status" in df_bookings.columns:
                                active_validations = get_active_validations_df(df_bookings)
                                clash_filter = active_validations[
                                    ((active_validations["Date"] == new_date_str) | (active_validations["Date"] == new_date.strftime("%Y-%m-%d"))) & 
                                    (active_validations["Room"] == new_room) & 
                                    (active_validations["Status"].str.lower() == "confirmed")
                                ]
                                for _, row in clash_filter.iterrows():
                                    try:
                                        if (selected_meeting_row["Room"] == new_room and 
                                            selected_meeting_row["Time Slot"] == row["Time Slot"]):
                                            continue
                                            
                                        ex_start, ex_end = [part.strip() for part in row["Time Slot"].split("-")]
                                        if new_start_idx < time_options.index(ex_end) and new_end_idx > time_options.index(ex_start):
                                            is_clashed = True
                                            clashed_by = row["Booked By"]
                                            clashed_slot = row["Time Slot"]
                                            break
                                    except Exception: 
                                        continue
                                    
                            if is_clashed:
                                st.error(f"⚠️ **Schedule Clash!** Already occupied by **{clashed_by}** ({clashed_slot}).")
                            else:
                                tracked_purpose = f"{selected_meeting_row['Purpose']} [RESCHED_TO:{new_date_str}]"
                                
                                cancel_payload = {"Action": "Cancel", "Date": selected_meeting_row["Date"], "Time_Slot": selected_meeting_row["Time Slot"], "Room": selected_meeting_row["Room"], "Purpose": tracked_purpose}
                                res_c = requests.post(st.secrets["SCRIPT_URL"], data=json.dumps(cancel_payload))
                                
                                book_payload = {"Action": "Book", "Date": new_date_str, "Time_Slot": new_time_slot, "Room": new_room, "Booked_By": selected_meeting_row["Booked By"], "Purpose": selected_meeting_row["Purpose"]}
                                res_b = requests.post(st.secrets["SCRIPT_URL"], data=json.dumps(book_payload))
                                
                                if res_b.status_code == 200:
                                    st.success("🔄 Booking successfully rescheduled!")
                                    subject = f"🔄 Meeting Rescheduled: {new_room} ({new_date_str})"
                                    body = (
                                        f"Dear Team,\n\n"
                                        f"Please note that the workspace has been rescheduled.\n\n"
                                        f"📍 Workspace: {new_room}\n"
                                        f"👤 Reserved By: {selected_meeting_row['Booked By']}\n"
                                        f"📅 Session Date: {new_date_str}\n"
                                        f"⏰ Time Window: {new_time_slot}\n"
                                        f"📝 Session Agenda: {selected_meeting_row['Purpose']}\n"
                                    )
                                    send_email_alert(subject, body)
                                    time.sleep(1.5)
                                    st.rerun()
                                else:
                                    st.error("Failed to alter remote database entries.")
            else: 
                st.info("No active upcoming bookings available to reschedule.")

    st.markdown("---")

# =========================================================
# 6. LIVE REFRESHED DASHBOARD FEED (SHOWN EVERYWHERE)
# =========================================================
st.subheader("📋 Active Schedule Table Feed")

if not df_bookings.empty:
    display_board = df_bookings.copy()
    
    def normalize_to_date_obj(d):
        d_str = str(d).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(d_str, fmt).date()
            except ValueError:
                continue
        return None

    display_board["_parsed_date"] = display_board["Date"].apply(normalize_to_date_obj)
    today = datetime.now().date()
    display_board = display_board.dropna(subset=["_parsed_date"])
    display_board = display_board[display_board["_parsed_date"] >= today]
    display_board["Date"] = display_board["_parsed_date"].astype(str)

    if not display_board.empty:
        def format_row(row):
            status = str(row["Status"]).strip().lower()
            purpose_text = str(row["Purpose"])
            row_date = str(row["Date"])
            room_name = "Main Meeting Room SOM" if str(row["Room"]).strip() == "Meeting Room SOM" else str(row["Room"]).strip()

            if "[RESCHED_TO:" in purpose_text:
                target_date = purpose_text.split("[RESCHED_TO:")[1].replace("]", "").strip()
                try:
                    target_date_obj = normalize_to_date_obj(target_date)
                    if target_date_obj:
                        target_date = target_date_obj.strftime("%Y-%m-%d")
                except Exception:
                    pass
                clean_purpose = purpose_text.split(" [RESCHED_TO:")[0]
                return {
                    "Date": f"~~{row_date}~~", 
                    "Time Slot": f"~~{row['Time Slot']}~~", 
                    "Room": f"~~{room_name}~~", 
                    "Booked By": f"~~{row['Booked By']}~~", 
                    "Purpose": clean_purpose, 
                    "Status/Notes": f"🔄 Rescheduled to {target_date}"
                }

            if status == "cancelled":
                return {
                    "Date": f"~~{row_date}~~", 
                    "Time Slot": f"~~{row['Time Slot']}~~", 
                    "Room": f"~~{room_name}~~", 
                    "Booked By": f"~~{row['Booked By']}~~", 
                    "Purpose": purpose_text, 
                    "Status/Notes": "❌ Cancelled & Now Open"
                }
                
            return {
                "Date": row_date, 
                "Time Slot": row["Time Slot"], 
                "Room": room_name, 
                "Booked By": row["Booked By"], 
                "Purpose": purpose_text, 
                "Status/Notes": "🟢 Active & Secured"
            }
                
        formatted_data = display_board.apply(format_row, axis=1, result_type="expand")
        formatted_data = formatted_data.sort_values(by="Date")
        
        st.dataframe(
            formatted_data[["Date", "Time Slot", "Room", "Booked By", "Purpose", "Status/Notes"]], 
            use_container_width=True, 
            hide_index=True
        )
    else:
        st.info("No active schedules booked for today onwards.")
else:
    st.info("System database is empty.")
