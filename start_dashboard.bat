@echo off
cd /d "%~dp0"
echo ============================================
echo   My Stock Helper - Starting Dashboard...
echo   PC Browser:     http://localhost:8501
echo   Mobile (Wi-Fi): http://192.168.29.128:8501
echo   (Keep this window open while using it)
echo ============================================
python -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0
pause
