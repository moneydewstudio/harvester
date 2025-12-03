import streamlit as st
from sickle import Sickle
from sickle.oaiexceptions import NoRecordsMatch
import pandas as pd
import requests

st.set_page_config(layout="wide")

st.title("OAI-PMH Harvester")

# --- 1. State Management ---
if 'records' not in st.session_state:
    st.session_state.records = []
if 'processed_records' not in st.session_state:
    st.session_state.processed_records = None

# --- 2. OAI-PMH Logic Functions ---

@st.cache_data(show_spinner=False)
def get_repository_info(repo_url):
    """Connects to the repository and fetches sets and metadata formats."""
    try:
        sickle = Sickle(repo_url, timeout=60) # Increased timeout
        sets = [{'setSpec': s.setSpec, 'setName': s.setName} for s in sickle.ListSets()]
        formats = [f.metadataPrefix for f in sickle.ListMetadataFormats()]

        if not sets:
            return None, None, "Repository has no sets defined."
        if not formats:
            return None, None, "Repository has no metadata formats defined."

        return sets, formats, None
    except requests.exceptions.RequestException as e:
        return None, None, f"A network error occurred: {e}"
    except Exception as e:
        return None, None, f"An unexpected error occurred: {e}"

def harvest_records(repo_url, set_spec, metadata_prefix):
    """Harvests records from the repository."""
    try:
        sickle = Sickle(repo_url, timeout=30)
        records_iterator = sickle.ListRecords(metadataPrefix=metadata_prefix, set=set_spec, ignore_deleted=True)
        # Convert iterator to a list and store metadata
        records = [rec.metadata for rec in records_iterator]
        return records, None
    except NoRecordsMatch:
        return [], None # Return empty list, not an error
    except requests.exceptions.RequestException as e:
        return None, f"A network error occurred during harvesting: {e}"
    except Exception as e:
        return None, f"An unexpected error occurred during harvesting: {e}"

# --- 3. User Interface ---

# Input for OAI-PMH repository URL
repo_url = st.text_input("Enter OAI-PMH Repository URL", "https://oai.datacite.org/oai")

if repo_url:
    with st.spinner("Connecting to repository..."):
        sets, formats, error = get_repository_info(repo_url)

    if error:
        st.error(f"Failed to connect to the repository: {error}")
    elif sets and formats:
        st.success("Successfully connected and fetched repository info.")

        col1, col2 = st.columns(2)
        with col1:
            set_options = {s['setName']: s['setSpec'] for s in sets}
            selected_set_name = st.selectbox("Select a Set", options=sorted(list(set_options.keys())))
            selected_set_spec = set_options[selected_set_name] if selected_set_name else None
        with col2:
            selected_format = st.selectbox("Select a Metadata Format", options=sorted(formats))

        if st.button("Harvest Records"):
            if selected_set_spec and selected_format:
                with st.spinner("Harvesting records... This may take a while."):
                    records, harvest_error = harvest_records(repo_url, selected_set_spec, selected_format)
                    if harvest_error:
                        st.error(f"Harvesting failed: {harvest_error}")
                    elif not records:
                        st.warning("No records found for the selected set and format.")
                        st.session_state.records = []
                        st.session_state.processed_records = None
                    else:
                        # Convert to DataFrame for processing
                        df = pd.DataFrame(records)

                        # Filter out records with "No abstract available"
                        if 'abstract' in df.columns:
                            initial_count = len(df)
                            # Ensure 'abstract' column is of string type for .str accessor
                            df['abstract'] = df['abstract'].astype(str)
                            df = df[~df['abstract'].str.contains("No abstract available", na=False)]
                            filtered_count = len(df)
                            st.info(f"Filtered out {initial_count - filtered_count} records with no abstract.")

                        # Store the filtered records (converting back to list of dicts)
                        st.session_state.records = df.to_dict('records')
                        st.session_state.processed_records = None
                        st.success(f"Successfully harvested {len(st.session_state.records)} records.")
                        st.rerun() # Rerun to update display immediately
            else:
                st.warning("Please make sure a set and format are selected.")

# --- 4. Data Display and Processing ---

if st.session_state.records:
    st.header("Harvested Data")

    # Display the correct dataframe
    if st.session_state.processed_records is not None:
        df_to_display = st.session_state.processed_records
    else:
        df_to_display = pd.DataFrame(st.session_state.records)

    st.dataframe(df_to_display)

    with st.expander("Post-Harvest Processing and Normalization"):
        st.write("This section allows you to normalize fields where multiple values have been consolidated into a single string (e.g., 'Term A; Term B').")

        # Use a fresh dataframe for processing based on the *original* harvest
        df_for_processing = pd.DataFrame(st.session_state.records)
        if not df_for_processing.empty:
            available_columns = sorted(df_for_processing.columns.tolist())
            column_to_normalize = st.selectbox("Select column to normalize:", options=available_columns)

            delimiter = st.text_input("Enter the delimiter:", ";")

            if st.button("Normalize Data"):
                if column_to_normalize and delimiter:
                    try:
                        processed_df = df_for_processing.copy()

                        # Ensure column is treated as string and handle missing values
                        processed_df[column_to_normalize] = processed_df[column_to_normalize].fillna('').astype(str).str.split(delimiter)

                        processed_df = processed_df.explode(column_to_normalize)

                        processed_df[column_to_normalize] = processed_df[column_to_normalize].str.strip()

                        st.session_state.processed_records = processed_df
                        st.success(f"Normalization complete. The dataset now has {len(processed_df)} records.")
                        st.rerun()

                    except Exception as e:
                        st.error(f"An error occurred during normalization: {e}")
                else:
                    st.warning("Please select a column and specify a delimiter.")
        else:
            st.info("No data available for processing.")
