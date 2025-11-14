import sys, pandas as pd, numpy as np, joblib, json, os, traceback, warnings, subprocess
from datetime import datetime
import firebase_admin
from firebase_admin import credentials, firestore

# --- Suppress warnings ---
warnings.filterwarnings("ignore", category=UserWarning, module="sklearn.base")
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")

# --- Import LIME and Matplotlib ---
try:
    import lime
    import lime.lime_tabular
    import matplotlib.pyplot as plt
    plt.switch_backend('Agg') # Use non-GUI backend
    print("LIME and Matplotlib imported.", file=sys.stderr)
    LIME_AVAILABLE = True
except ImportError:
    print("Warning: 'lime' or 'matplotlib' not installed. Explanations skipped.", file=sys.stderr)
    plot_filename = "explanation_error.png"; 
    try:
        plt.figure(figsize=(5,1)); plt.text(0.5, 0.5, "Explanation requires LIME\nRun 'pip3 install lime'", ha='center', va='center', color='red'); plt.axis('off'); plt.savefig(plot_filename, bbox_inches='tight'); plt.close()
    except Exception as plot_err:
        print(f"Error creating placeholder plot: {plot_err}", file=sys.stderr)
    LIME_AVAILABLE = False

# --- Import Image/Gemini ---
try:
    import PIL.Image
    import google.generativeai as genai
    from dotenv import load_dotenv
    print("Image/Gemini libraries imported.", file=sys.stderr)
    IMAGE_ANALYSIS_AVAILABLE = True
except ImportError:
    print("Warning: 'Pillow' or 'google-generativeai' not found. Image analysis disabled.", file=sys.stderr)
    IMAGE_ANALYSIS_AVAILABLE = False

# --- Import from analysis_engine ---
try:
    from analysis_engine import (
        preprocess_clinical_data,
        predict_pathway_fingerprint,
        classify_subtype,
        generate_report,
        pathway_symptom_map,
        FEATURE_NAME_MAP
    )
    print("Successfully imported from analysis_engine.", file=sys.stderr)
except ImportError as e:
    error_msg = f"CRITICAL Error: Cannot import from analysis_engine.py: {e}"
    print(error_msg, file=sys.stderr); print(json.dumps({"error": error_msg})); sys.exit(1)

# --- Initialize Firebase ---
db = None
try:
    creds_path = os.path.join(os.path.dirname(__file__), "firebase_creds.json")
    if os.path.exists(creds_path):
        cred = credentials.Certificate(creds_path)
        if not firebase_admin._apps:
            firebase_admin.initialize_app(cred)
        db = firestore.client(); print("Firebase initialized.", file=sys.stderr)
    else:
        print("Warning: firebase_creds.json not found. Firestore disabled.", file=sys.stderr)
except Exception as e:
    print(f"Warning: Firebase init error: {e}. Firestore disabled.", file=sys.stderr)

# --- Initialize Gemini Model (for image analysis) ---
vision_model = None
if IMAGE_ANALYSIS_AVAILABLE:
    load_dotenv()
    API_KEY = os.getenv("GEMINI_API_KEY")
    if API_KEY and API_KEY != "YOUR_API_KEY_HERE":
        try:
            genai.configure(api_key=API_KEY)
            vision_model = genai.GenerativeModel('models/gemini-pro-latest') # Use your verified model
            print("Gemini Vision model configured.", file=sys.stderr)
        except Exception as e:
            print(f"Error configuring Gemini Vision: {e}", file=sys.stderr)
            IMAGE_ANALYSIS_AVAILABLE = False
    else:
        print("Warning: API Key not found. Image analysis disabled.", file=sys.stderr)
        IMAGE_ANALYSIS_AVAILABLE = False

# --- V3 Food Image Classifier (with Recommendations) ---
def classify_food_image(image_path):
    """Analyzes a food image using Gemini for items, type, impact, and recommendations."""
    if not IMAGE_ANALYSIS_AVAILABLE or not vision_model:
        return ["Image analysis disabled."], "unknown", "medium", "N/A", "N/A" # Default values
    
    try:
        print(f"Analyzing image: {image_path}", file=sys.stderr)
        img = PIL.Image.open(image_path)
        
        prompt = """
You are a concise diabetic nutrition coach. Analyze this image of a meal.
1. Identify the primary food items (e.g., "White Rice", "Lentil Curry").
2. Classify the overall meal as 'healthy', 'unhealthy', or 'neutral'.
3. Estimate the 'glycemic_impact' as 'low', 'medium', or 'high' based on the visible carbs AND portion size.
4. Identify the *single* food item that is the 'primary_impact_item' (the main source of the glycemic impact, e.g., "White Rice", "Fries", "Soda", or "None").
5. Suggest a 'quick_add': a *small, simple food* (like 'a side of yogurt', 'a handful of nuts', 'a glass of water') that could be added to *this specific meal* to slightly improve its balance.
6. Suggest a 'smart_swap': a *long-term replacement* for the 'primary_impact_item' (e.g., 'Swap White Rice for Millets or Quinoa', 'Swap Soda for Sparkling Water').

Return ONLY as a JSON object with six keys: "food_items", "food_type", "glycemic_impact", "primary_impact_item", "quick_add", "smart_swap".

Example 1 (Good):
{"food_items": ["Large Salad", "Grilled Chicken", "Water"], "food_type": "healthy", "glycemic_impact": "low", "primary_impact_item": "None", "quick_add": "Add a few almonds for healthy fats.", "smart_swap": "This is a great meal. Keep it up!"}

Example 2 (Bad):
{"food_items": ["Large Pepperoni Pizza", "Large Soda"], "food_type": "unhealthy", "glycemic_impact": "high", "primary_impact_item": "Pizza Crust", "quick_add": "Add a simple green salad before the pizza.", "smart_swap": "Try a whole-wheat crust or cauliflower crust next time."}

Example 3 (Medium):
{"food_items": ["White Rice", "Lentil Curry", "Carrots"], "food_type": "neutral", "glycemic_impact": "high", "primary_impact_item": "White Rice", "quick_add": "Add a side of plain yogurt (curd) to add protein and fat.", "smart_swap": "Swap the White Rice for Brown Rice or Millets tomorrow."}
"""
        
        response = vision_model.generate_content([prompt, img])
        json_str = response.text.strip().replace('```json', '').replace('```', '').strip()
        data = json.loads(json_str)

        food_items = data.get("food_items", ["Could not identify"])
        food_type = data.get("food_type", "unknown")
        glycemic_impact = data.get("glycemic_impact", "medium")
        quick_add = data.get("quick_add", "N/A")
        smart_swap = data.get("smart_swap", "N/A")

        print(f"Image analysis complete. Type: {food_type}, Impact: {glycemic_impact}", file=sys.stderr)
        return food_items, food_type, glycemic_impact, quick_add, smart_swap

    except Exception as e:
        error_msg = f"Gemini Vision Error: {e}"
        print(error_msg, file=sys.stderr)
        return [error_msg], "unknown", "medium", "N/A", "N/A"

# --- V3 Pathway Impact Estimator (Stronger Differentiation) ---
def estimate_pathway_impact(food_type, glycemic_impact):
    """Estimates impact of food on pathways, now with stronger differentiation."""
    impact = {'Insulin Secretion Pathway': 0.0, 'Inflammatory Response Pathway': 0.0, 'Glucose Metabolism Pathway': 0.0}
    
    # Base impact from food type
    if food_type == "healthy":
        impact['Inflammatory Response Pathway'] -= 0.15 # Strong positive
        impact['Glucose Metabolism Pathway'] -= 0.10 # Strong positive
    elif food_type == "unhealthy":
        impact['Inflammatory Response Pathway'] += 0.20 # Strong negative
        impact['Glucose Metabolism Pathway'] += 0.20 # Strong negative
        
    # Modifier from glycemic/portion impact - significantly stronger
    if glycemic_impact == "low":
        impact['Glucose Metabolism Pathway'] -= 0.20 # Clear positive effect
        impact['Insulin Secretion Pathway'] -= 0.05
    elif glycemic_impact == "medium":
        impact['Glucose Metabolism Pathway'] += 0.15 # Moderate negative effect
        impact['Insulin Secretion Pathway'] += 0.05
    elif glycemic_impact == "high":
        impact['Glucose Metabolism Pathway'] += 0.40 # Very strong negative effect!
        impact['Insulin Secretion Pathway'] += 0.20 # Strong stress on insulin
        impact['Inflammatory Response Pathway'] += 0.10 # High sugar is inflammatory

    return impact

# --- Other Helper Functions (Save/Get logs, Calculate trends) ---
def save_daily_log(user_id, date_str, fingerprint, items):
    if not db: return
    try:
        log_ref = db.collection('user_logs').document(user_id).collection('daily_logs').document(date_str)
        fp_dict = {k: float(v) for k, v in fingerprint.to_dict(orient='records')[0].items()}
        log_ref.set({'timestamp': firestore.SERVER_TIMESTAMP, 'fingerprint': fp_dict, 'logged_items': items})
        print(f"Saved log for {user_id}", file=sys.stderr)
    except Exception as e:
        print(f"Firestore save error: {e}", file=sys.stderr)

def get_historical_data(user_id, limit=7):
    if not db: return []
    try:
        logs_ref = db.collection('user_logs').document(user_id).collection('daily_logs').order_by('timestamp', direction=firestore.Query.DESCENDING).limit(limit)
        history = [doc.to_dict() for doc in logs_ref.stream() if doc.to_dict().get('fingerprint')]
        print(f"Retrieved {len(history)} logs", file=sys.stderr)
        return history
    except Exception as e:
        print(f"Firestore get error: {e}", file=sys.stderr); return []

def calculate_trends(history):
    if len(history) < 2: return "Not enough data for trends."
    
    latest_fp = history[0].get('fingerprint', {}); prev_fp = history[1].get('fingerprint', {})
    if not isinstance(latest_fp, dict) or not isinstance(prev_fp, dict):
        return "Error: Invalid history data."
    
    trend = "Recent Trends:\n"; changed = False;
    primary = max(latest_fp, key=latest_fp.get, default=None); delta_p = 0.0
    
    for p in pathway_symptom_map:
        l_s, p_s = float(latest_fp.get(p, 0.0)), float(prev_fp.get(p, 0.0)); d = l_s - p_s
        if abs(d) > 0.01:
            changed = True; c = "Increased" if d > 0 else "Decreased";
            trend += f"- {p}: {c} ({d:+.2f}).\n";
            if p == primary: delta_p = d
            
    if not changed: trend += "- Pathway scores stable.\n"
    
    items = history[0].get('logged_items', []); 
    if items and items != ["Initial Data Upload"]:
        trend += f"\nLast log: {', '.join(items)}. "
        log_t = "";
        if any("healthy" in str(i).lower() for i in items): log_t="healthy"
        elif any("unhealthy" in str(i).lower() for i in items): log_t="unhealthy"
        
        if changed and primary:
            if delta_p > 0 and log_t == "unhealthy":
                trend += f"Increase in {primary} might relate."
            elif delta_p < 0 and log_t == "healthy":
                trend += f"Healthy choices helping {primary}!"
                
    return trend.strip()

# --- LIME Explanation Function (Unchanged) ---
def format_lime_feature(feature_string):
    try:
        for key, readable_name in FEATURE_NAME_MAP.items():
            if feature_string.startswith(f"{key}="):
                value = feature_string.split('=')[-1].strip()
                value_str = "Yes" if value == '1' else ("No" if value == '0' else value)
                return f"{readable_name}: {value_str}"
        if key in feature_string:
            modified_string = feature_string.replace(key, readable_name)
            modified_string = modified_string.replace("= 1.00", "= Yes").replace("= 0.00", "= No")
            return modified_string
        return feature_string
    except:
        return feature_string

def create_lime_explanation_plot(model, training_data, data_to_predict, feature_names):
    if not LIME_AVAILABLE:
        print("LIME library not available. Skipping plot.", file=sys.stderr)
        plot_filename = "explanation_error.png"; 
        try:
            plt.figure(figsize=(5,1)); plt.text(0.5, 0.5, "Explanation requires LIME\nRun 'pip3 install lime'", ha='center', va='center', color='red'); plt.axis('off'); plt.savefig(plot_filename, bbox_inches='tight'); plt.close()
        except Exception as plot_err:
            print(f"Error creating placeholder plot: {plot_err}", file=sys.stderr)
        return plot_filename

    print("Creating LIME explanation...", file=sys.stderr)
    try:
        if data_to_predict is None or data_to_predict.empty:
            raise ValueError("Input data for LIME is empty.")

        fingerprint_temp = predict_pathway_fingerprint(model, data_to_predict)
        if fingerprint_temp.empty:
            raise ValueError("Fingerprint prediction failed before LIME.")

        numeric_scores = pd.to_numeric(fingerprint_temp.iloc[0], errors='coerce').fillna(0.0)
        if numeric_scores.empty:
            raise ValueError("Numeric scores could not be determined.")
            
        primary_pathway_name = numeric_scores.idxmax()
        primary_pathway_index = list(pathway_symptom_map.keys()).index(primary_pathway_name)

        explainer = lime.lime_tabular.LimeTabularExplainer(
            training_data=training_data.values,
            feature_names=feature_names,
            mode='regression'
        )

        def predict_fn_primary(data_np):
            df_temp = pd.DataFrame(data_np, columns=feature_names)
            for col in df_temp.columns:
                if col == 'Age':
                    df_temp[col] = pd.to_numeric(df_temp[col], errors='coerce').fillna(0)
            df_temp = df_temp.reindex(columns=feature_names, fill_value=0)
            predictions = model.predict(df_temp)
            return predictions[:, primary_pathway_index]

        explanation = explainer.explain_instance(
            data_to_predict.iloc[0].values.astype(float),
            predict_fn_primary,
            num_features=8
        )
        
        exp_list = explanation.as_list(); exp_list = [f for f in exp_list if abs(f[1]) > 1e-4]
        if not exp_list: raise ValueError("LIME returned no significant features.")
        
        labels = [format_lime_feature(f[0]) for f in exp_list]; values = [f[1] for f in exp_list]
        colors = ['#d65f5f' if v > 0 else '#60b45d' for v in values]
        
        fig, ax = plt.subplots(figsize=(10, 7)); ax.barh(labels, values, color=colors)
        ax.set_title(f'Top Factors Influencing "{primary_pathway_name}" Score', fontsize=16, pad=20)
        ax.set_xlabel('Impact on Pathway Score (Red = Increases Score, Green = Decreases Score)', fontsize=11)
        ax.invert_yaxis(); plt.subplots_adjust(left=0.45)
        
        plot_filename = "explanation.png"
        plt.savefig(plot_filename, bbox_inches='tight'); plt.close(fig)
        print(f"LIME plot created: {plot_filename}", file=sys.stderr)
        return plot_filename

    except Exception as e:
        error_msg = f"Error during LIME plot generation: {e}"
        print(error_msg, file=sys.stderr); print(traceback.format_exc(), file=sys.stderr)
        plot_filename = "explanation_error.png"
        try:
            plt.figure(figsize=(5,1)); plt.text(0.5, 0.5, f"Error: {e}", ha='center', va='center', color='red', wrap=True); plt.axis('off'); plt.savefig(plot_filename, bbox_inches='tight'); plt.close()
        except Exception as plot_err:
            print(f"Error creating placeholder plot: {plot_err}", file=sys.stderr)
        return plot_filename

# --- Main Execution Logic ---
if __name__ == "__main__":
    results = {};
    action = sys.argv[1] if len(sys.argv) > 1 else None
    filepath_or_log_type = sys.argv[2] if len(sys.argv) > 2 else None
    user_id = "demo_patient_001"
    
    print(f"\n--- predict_web.py V3 (LIME, Portion Control) ---", file=sys.stderr)
    print(f"Action: {action}, Input: {filepath_or_log_type}", file=sys.stderr)

    try:
        model_path = 'pathway_model.pkl'
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Model file not found: {model_path}")
        pathway_model = joblib.load(model_path); print("Pathway model loaded.", file=sys.stderr)
        model_feature_names = pathway_model.feature_names_in_

        if action == "initial_report" and filepath_or_log_type:
            print("Calling LLM extractor...", file=sys.stderr)
            python_executable = sys.executable; extractor_script = 'llm_extractor.py'
            if not os.path.exists(extractor_script):
                raise FileNotFoundError("llm_extractor.py not found.")
            
            extractor_command = [python_executable, extractor_script, filepath_or_log_type]
            process = subprocess.run(extractor_command, capture_output=True, text=True, check=False, encoding='utf-8')

            if process.stderr:
                print(f"LLM Extractor stderr:\n{process.stderr}", file=sys.stderr)
            if process.returncode != 0:
                raise RuntimeError(f"LLM extractor script failed. See logs.")
            
            try:
                extracted_data = json.loads(process.stdout.strip())
            except json.JSONDecodeError:
                raise ValueError(f"LLM extractor returned invalid JSON. Output: {process.stdout}")

            if 'error' in extracted_data:
                raise ValueError(f"LLM extraction failed: {extracted_data['error']}")
            
            print("LLM extraction successful.", file=sys.stderr)
            user_df = pd.DataFrame([extracted_data])
            
            processed_patient = preprocess_clinical_data(user_df)
            processed_patient = processed_patient.reindex(columns=model_feature_names, fill_value=0)

            fingerprint = predict_pathway_fingerprint(pathway_model, processed_patient)
            subtype = classify_subtype(fingerprint)
            report = generate_report(subtype)

            results['fingerprint'] = fingerprint.to_dict(orient='records')[0]
            results['subtype'] = subtype
            results['report'] = report
            
            explanation_image = "explanation_skipped.png"
            if LIME_AVAILABLE:
                try:
                    reference_csv_path = 'Diabetes_data_upload.csv'
                    if not os.path.exists(reference_csv_path):
                        raise FileNotFoundError(f"Reference data '{reference_csv_path}' for LIME not found.")
                    reference_df_full = pd.read_csv(reference_csv_path)
                    X_ref_processed_full = preprocess_clinical_data(reference_df_full.drop('class', axis=1))
                    X_ref_processed_full = X_ref_processed_full.reindex(columns=model_feature_names, fill_value=0)
                    
                    explanation_image = create_lime_explanation_plot(pathway_model, X_ref_processed_full, processed_patient, model_feature_names)
                except Exception as lime_e:
                    print(f"Error during LIME for initial report: {lime_e}", file=sys.stderr)
                    explanation_image = "explanation_error.png"
            else:
                 results['explanation_image'] = "explanation_error.png"

            results['explanation_image'] = explanation_image
            initial_timestamp_str = datetime.now().strftime("%Y-%m-%d_%H%M%S.%f")
            save_daily_log(user_id, initial_timestamp_str, fingerprint, ["Initial Report from Upload"])
        
        elif action == "daily_log" and filepath_or_log_type:
            log_input = filepath_or_log_type
            # --- MODIFIED LINE ---
            food_items, food_type, glycemic_impact, quick_add, smart_swap = ["N/A"], "unknown", "medium", "N/A", "N/A"
            
            if any(ext in log_input.lower() for ext in ['.png', '.jpg', '.jpeg', '.webp']):
                # --- MODIFIED LINE ---
                food_items, food_type, glycemic_impact, quick_add, smart_swap = classify_food_image(log_input)
                if os.path.exists(log_input): os.remove(log_input)
            else:
                results['error'] = 'Invalid daily log. No image file path received.'
            
            if 'error' not in results:
                pathway_impact = estimate_pathway_impact(food_type, glycemic_impact)
                history = get_historical_data(user_id, limit=1)
                
                if history:
                    latest_fingerprint_dict = history[0].get('fingerprint', {})
                    latest_fingerprint_series = pd.Series(latest_fingerprint_dict)
                    today_fingerprint_series = latest_fingerprint_series.copy()
                    
                    for pathway, impact_value in pathway_impact.items():
                        if pathway in today_fingerprint_series:
                            today_fingerprint_series[pathway] = max(0, min(5, float(today_fingerprint_series[pathway]) + impact_value))
                    
                    today_fingerprint = pd.DataFrame(today_fingerprint_series).T
                    today_timestamp_str = datetime.now().strftime("%Y-%m-%d_%H%M%S.%f")
                    save_daily_log(user_id, today_timestamp_str, today_fingerprint, food_items)
                    
                    updated_history = get_historical_data(user_id, limit=7)
                    trend_analysis = calculate_trends(updated_history)
                    
                    # --- MODIFIED BLOCK ---
                    results['daily_update'] = {
                        'logged_items': food_items,
                        'today_fingerprint': today_fingerprint.to_dict(orient='records')[0],
                        'trend_analysis': trend_analysis,
                        'food_type': food_type,
                        'glycemic_impact': glycemic_impact,
                        'quick_add_recommendation': quick_add,
                        'smart_swap_recommendation': smart_swap
                    }
                    # --- END MODIFIED BLOCK ---
                else:
                    results['error'] = 'No previous data found. Please generate initial report first.'
        else:
            results['error'] = f"Invalid action ('{action}') or missing input."

    except Exception as e:
        error_msg = f"Main Error: {e}"
        results['error'] = error_msg
        print(f"Error: {results['error']}", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)

    print(json.dumps(results if results else {"error": "Processing failed."}))