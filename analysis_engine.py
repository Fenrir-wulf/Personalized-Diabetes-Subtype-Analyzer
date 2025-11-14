import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestRegressor
import joblib
import traceback
import sys

print("--- Loading Analysis Engine (Version: Final with ALL Fixes) ---", file=sys.stderr)

# --- Translation dictionary for clearer feature names (Fixes ImportError) ---
FEATURE_NAME_MAP = {
    'Age': 'Age', 'Gender': 'Gender', 'Polyuria': 'Frequent Urination',
    'Polydipsia': 'Excessive Thirst', 'sudden weight loss': 'Sudden Weight Loss',
    'weakness': 'Weakness', 'Polyphagia': 'Excessive Hunger',
    'Genital thrush': 'Genital Thrush', 'visual blurring': 'Visual Blurring',
    'Itching': 'Itching', 'Irritability': 'Irritability',
    'delayed healing': 'Delayed Healing', 'partial paresis': 'Partial Paresis',
    'muscle stiffness': 'Muscle Stiffness', 'Alopecia': 'Hair Loss', 'Obesity': 'Obesity'
}

# --- KNOWLEDGE BASE DEFINITIONS ---
pathway_symptom_map = {
    'Insulin Secretion Pathway': ['Polyuria', 'Polydipsia'],
    'Inflammatory Response Pathway': ['weakness', 'Itching', 'Irritability', 'delayed healing'],
    'Glucose Metabolism Pathway': ['Polyphagia', 'sudden weight loss', 'Obesity']
}

complication_map = {
    'Insulin Secretion Pathway': {
        'primary_complication': 'Diabetic Nephropathy (Kidney Disease)',
        'other_complications': ['Diabetic Retinopathy (Eye Damage)'],
        'symptoms_nephropathy': ['Swelling in legs/ankles', 'Increased need to urinate at night', 'Foamy urine'],
        'symptoms_retinopathy': ['Blurred vision', 'Floaters', 'Vision loss']
    },
    'Inflammatory Response Pathway': {
        'primary_complication': 'Cardiovascular Complications (Heart Disease & Stroke)',
        'other_complications': ['Peripheral Artery Disease (PAD)'],
        'symptoms_cardio': ['Chest pain/discomfort', 'Shortness of breath', 'Unexplained fatigue', 'Swelling in legs'],
        'symptoms_pad': ['Leg pain when walking (claudication)', 'Cold feet', 'Sores on feet that heal slowly']
    },
    'Glucose Metabolism Pathway': {
        'primary_complication': 'Diabetic Neuropathy (Nerve Damage)',
        'other_complications': ['Gastroparesis (Stomach Nerve Damage)'],
        'symptoms_neuropathy': ['Numbness or tingling in feet/hands', 'Burning sensations', 'Sharp pains or cramps', 'Loss of balance'],
        'symptoms_gastroparesis': ['Nausea', 'Vomiting undigested food', 'Feeling full quickly', 'Bloating']
    },
     'Low Risk': {
         'primary_complication': 'General population risk (low)',
         'other_complications': [],
         'symptoms_watch': ['Monitor for any emergence of classic diabetes symptoms (e.g., increased thirst, frequent urination)']
     }
}

subtype_strategy_map = {
     'Low Risk Profile': {
        'description': "Low predicted activity across key pathways.",
        'therapeutic_strategy': ['Maintain healthy lifestyle', 'Regular check-ups'],
        'complication_info': complication_map.get('Low Risk', {}),
        'disclaimer': 'IMPORTANT: Not medical advice. Consult a professional.'
    },
     'Classic Insulin-Deficient': {
        'description': "Primarily driven by insulin secretion issues.",
        'therapeutic_strategy': ['Metformin', 'Sulfonylureas', 'GLP-1 Agonists'],
        'complication_info': complication_map.get('Insulin Secretion Pathway', {}),
        'disclaimer': 'IMPORTANT: Not medical advice. Consult a professional.'
    },
    'Inflammatory-Metabolic': {
        'description': "Combination of metabolic issues and inflammation.",
        'therapeutic_strategy': ['Anti-inflammatory Diet', 'Exercise', 'Metformin', 'Thiazolidinediones'],
        'complication_info': complication_map.get('Inflammatory Response Pathway', {}),
        'disclaimer': 'IMPORTANT: Not medical advice. Consult a professional.'
    },
    'General Metabolic Disruption': {
        'description': "Balanced disruption or mixed profile.",
        'therapeutic_strategy': ['Lifestyle Changes', 'Metformin', 'SGLT2 Inhibitors'],
        'complication_info': complication_map.get('Glucose Metabolism Pathway', {}),
        'disclaimer': 'IMPORTANT: Not medical advice. Consult a professional.'
    }
}


# --- CORE FUNCTIONS ---
def preprocess_clinical_data(df):
    processed_df = df.copy()
    all_expected_symptoms = [symptom for sublist in pathway_symptom_map.values() for symptom in sublist]
    potential_demo_cols = ['Age', 'Gender']; all_expected_cols = set(all_expected_symptoms + potential_demo_cols)
    for col in processed_df.select_dtypes(include=['object']).columns:
        if col in ['Age']: continue
        processed_df[col] = processed_df[col].fillna('No').astype(str).str.strip().str.capitalize()
        value_map = {'Yes': 1, 'No': 0, 'Positive': 1, 'Negative': 0, 'Male': 1, 'Female': 0}
        processed_df[col] = processed_df[col].map(value_map).fillna(0).astype(int)
    for col in all_expected_symptoms:
         if col not in processed_df.columns: processed_df[col] = 0
    if 'Age' in processed_df.columns: processed_df['Age'] = pd.to_numeric(processed_df['Age'], errors='coerce').fillna(0).astype(int)
    elif 'Age' in all_expected_cols: processed_df['Age'] = 0
    if 'Gender' not in processed_df.columns and 'Gender' in all_expected_cols: processed_df['Gender'] = 0
    return processed_df

def predict_pathway_fingerprint(model, patient_data):
    try:
        model_features = model.feature_names_in_
        patient_features = patient_data.reindex(columns=model_features, fill_value=0)
        if patient_features.isnull().values.any(): patient_features = patient_features.fillna(0)
        predicted_scores = model.predict(patient_features)
        fingerprint = pd.DataFrame(predicted_scores, columns=pathway_symptom_map.keys(), index=patient_data.index)
        return fingerprint
    except Exception as e:
        print(f"Fingerprint prediction error: {e}", file=sys.stderr); print(traceback.format_exc(), file=sys.stderr)
        return pd.DataFrame(columns=pathway_symptom_map.keys())

def classify_subtype(fingerprint_df):
    print("--- DISCLAIMER: Educational tool, NOT medical diagnosis. ---", file=sys.stderr)
    if fingerprint_df.empty or fingerprint_df.isnull().all().all(): return 'Unknown'
    scores = fingerprint_df.iloc[0]; numeric_scores = pd.to_numeric(scores, errors='coerce').fillna(0.0)
    low_risk_threshold = 1.0; max_score = numeric_scores.max() if not numeric_scores.empty else 0.0
    if max_score < low_risk_threshold: print(f"Max score ({max_score:.2f}) < threshold. Low Risk.", file=sys.stderr); return 'Low Risk Profile'
    primary_driver = numeric_scores.idxmax(); sorted_scores = numeric_scores.sort_values(ascending=False)
    primary_score = sorted_scores[0]; secondary_score = sorted_scores[1] if len(sorted_scores) > 1 else 0.0
    closeness_ratio_threshold = 0.85; epsilon = 1e-6
    patient_subtype = 'General Metabolic Disruption'
    if primary_driver == 'Insulin Secretion Pathway':
        if (secondary_score == 0 or primary_score / (secondary_score + epsilon) > (1 / closeness_ratio_threshold)): patient_subtype = 'Classic Insulin-Deficient'
        else: print("Pathways close. General/Mixed.", file=sys.stderr)
    elif primary_driver == 'Inflammatory Response Pathway':
        if (secondary_score == 0 or primary_score / (secondary_score + epsilon) > (1 / closeness_ratio_threshold)): patient_subtype = 'Inflammatory-Metabolic'
        else: print("Pathways close. General/Mixed.", file=sys.stderr)
    print(f"Final classification: {patient_subtype}", file=sys.stderr)
    return patient_subtype

def generate_report(subtype):
    """Generates the personalized report including multiple complications."""
    print(f"Generating report for subtype: {subtype}", file=sys.stderr)
    disclaimer = "IMPORTANT: This report provides general information based on symptom patterns and potential biological links. It is NOT a medical diagnosis or treatment plan. Always consult a qualified healthcare professional."
    strategy_info = subtype_strategy_map.get(subtype)
    if not strategy_info:
        print(f"Error: Subtype definition not found for '{subtype}'", file=sys.stderr)
        return {"error": f"Report definition missing for '{subtype}'.", "disclaimer": disclaimer}
    final_report = {
        'description': strategy_info.get('description', 'N/A'),
        'therapeutic_strategy': strategy_info.get('therapeutic_strategy', []),
        'primary_future_complication_risk': 'N/A', 'other_potential_complications': [],
        'primary_symptoms_to_watch': [], 'other_symptoms_to_watch': {}, 'disclaimer': disclaimer
    }
    complication_details = strategy_info.get('complication_info', {})
    if isinstance(complication_details, dict) and complication_details:
        final_report['primary_future_complication_risk'] = complication_details.get('primary_complication', 'N/A')
        final_report['other_potential_complications'] = complication_details.get('other_complications', [])
        symptom_key_map = {
            'Kidney': 'symptoms_nephropathy', 'Cardio': 'symptoms_cardio', 'Neuro': 'symptoms_neuropathy',
            'Eye': 'symptoms_retinopathy', 'PAD': 'symptoms_pad', 'Stomach': 'symptoms_gastroparesis',
            'low': 'symptoms_watch'
        }
        primary_comp_name = final_report['primary_future_complication_risk']
        primary_symptom_key = None
        for keyword, symptom_list_key in symptom_key_map.items():
            if keyword.lower() in primary_comp_name.lower():
                primary_symptom_key = symptom_list_key
                break
        if primary_symptom_key and primary_symptom_key in complication_details:
            final_report['primary_symptoms_to_watch'] = complication_details.get(primary_symptom_key, [])
        elif not final_report['primary_symptoms_to_watch']:
             final_report['primary_symptoms_to_watch'] = ['Consult doctor for details.']
        final_report['other_symptoms_to_watch'] = {}
        for comp_name in final_report['other_potential_complications']:
            other_symptom_key = None
            for keyword, symptom_list_key in symptom_key_map.items():
                if keyword.lower() in comp_name.lower():
                    other_symptom_key = symptom_list_key
                    break
            if other_symptom_key and other_symptom_key in complication_details:
                symptom_list = complication_details.get(other_symptom_key, [])
                if symptom_list:
                     final_report['other_symptoms_to_watch'][comp_name] = symptom_list
    return final_report

if __name__ == '__main__':
    # ... (self-test block, can be left as is) ...
    pass