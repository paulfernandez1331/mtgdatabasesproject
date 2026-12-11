# Deploy on Streamlit Community Cloud

Public GitHub repo + read-only MongoDB Atlas. The app entrypoint is **`streamlit_app.py`** at the repo root.

## 0. Atlas prerequisites (do this first)

1. Create a **read-only** database user on the `mtg` database (readAnyDatabase or read on `mtg` only).
2. **Network Access → Add IP Address → Allow Access from Anywhere** (`0.0.0.0/0`).  
   Streamlit Community Cloud egress IPs are not fixed; without `0.0.0.0/0` the app cannot reach Atlas.
3. Copy the connection string for that read-only user (SRV form). Do **not** use the write user in the app.

## 1. Push this project to GitHub

After you create an empty **public** GitHub repository and share its URL with us, we will:

```bash
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin cursor/dashboard-redesign-2901
# optional: also publish main
```

(Do not commit `.env` or `.streamlit/secrets.toml` — both are gitignored.)

## 2. Create the Streamlit Cloud app

1. Open [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. **New app**.
3. Select:
   - **Repository:** your public repo  
   - **Branch:** `cursor/dashboard-redesign-2901` (or `main` once you merge)  
   - **Main file path:** `streamlit_app.py`
4. Open **Advanced settings**:
   - **Python version:** 3.12 (matches `runtime.txt`)
   - **Secrets:** paste the TOML below (real values, not placeholders)

```toml
MONGODB_URI = "mongodb+srv://READONLY_USER:PASSWORD@CLUSTER/mtg?retryWrites=true&w=majority"
```

5. Click **Deploy**. Wait for the build log to finish (`pip install -r requirements.txt`, then Streamlit boot).

## 3. Verify

- Top bar should show Mongo connected (not a red configuration error).
- Load a sample deck pod and click **Rate pod**.
- If you see a connection timeout: re-check Atlas `0.0.0.0/0` and that the URI user is read-only with access to `mtg`.

## 4. Local run (optional)

```bash
python -m venv .venv
.\.venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
# edit secrets.toml — or use .env from .env.example
streamlit run streamlit_app.py
```

## Notes

- The app **never writes** to Mongo. ETL refresh scripts need a separate write URI and are not used in Cloud.
- Rotate any URI that was ever pasted into chat or a public gist.
- Screenshots and design notes in the repo are fine to keep public; secrets are not.
