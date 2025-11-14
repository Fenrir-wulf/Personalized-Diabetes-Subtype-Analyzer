import google.generativeai as genai
import os, sys, pandas as pd, PyPDF2, traceback, json
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
model = None
if API_KEY and API_KEY != "YOUR_API_KEY_HERE":
    try:
        genai.configure(api_key=API_KEY)
        model = genai.GenerativeModel('models/gemini-pro-latest') # Use your verified model
        print("Gemini API configured.", file=sys.stderr)
    except Exception as e:
        print(f"Error configuring Gemini API: {e}.", file=sys.stderr)
else:
    print("Warning: GEMINI_API_KEY not found. LLM extraction disabled for PDF/TXT.", file=sys.stderr)

REQUIRED_FEATURES = [
    'Age', 'Gender', 'Polyuria', 'Polydipsia', 'sudden weight loss', 'weakness',
    'Polyphagia', 'Genital thrush', 'visual blurring', 'Itching', 'Irritability',
    'delayed healing', 'partial paresis', 'muscle stiffness', 'Alopecia', 'Obesity'
]

def extract_text_from_pdf(pdf_filepath):
    try:
        text_content = ""
        with open(pdf_filepath, 'rb') as pdf_file:
            reader = PyPDF2.PdfReader(pdf_file)
            if reader.is_encrypted:
                 try: reader.decrypt('')
                 except Exception: print(f"Warning: Could not decrypt PDF.", file=sys.stderr)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text: text_content += page_text + "\n"
        if not text_content:
             print("Warning: No text extracted (image-based PDF?).", file=sys.stderr)
             return None
        print("Successfully extracted text from PDF.", file=sys.stderr)
        return text_content
    except Exception as e:
        print(f"Error reading PDF '{pdf_filepath}': {e}", file=sys.stderr)
        return None

def extract_features_from_text(report_text):
    if not model:
        return {"error": "Gemini API not configured or key is missing."}
    if not report_text or len(report_text) < 20:
         return {"error": "Invalid or empty text content."}
    
    prompt = f"""
    Analyze the clinical text and extract values for: {', '.join(REQUIRED_FEATURES)}.
    Output 'Yes'/'No' for symptoms (e.g., Polyuria).
    Output 'Male'/'Female' for Gender.
    Output the numerical Age (e.g., 55).
    If not mentioned, output 'Not Mentioned'.
    Format ONLY as a single line CSV string with header:
    Age,Gender,Polyuria,Polydipsia,sudden weight loss,weakness,Polyphagia,Genital thrush,visual blurring,Itching,Irritability,delayed healing,partial paresis,muscle stiffness,Alopecia,Obesity
    Example: 55,Male,Yes,No,Not Mentioned,...

    Report Text:
    ---
    {report_text[:15000]}
    ---
    Extracted CSV line:
    """
    try:
        print("Sending text to Gemini API...", file=sys.stderr)
        response = model.generate_content(prompt)
        if not response.parts: raise ValueError("Gemini API returned empty response.")
        csv_line = response.text.strip().replace('```csv','').replace('```','').split('\n')[-1].strip()
        print(f"Received response line: {csv_line}", file=sys.stderr)
        
        values = [val.strip() for val in csv_line.split(',')]
        if len(values) != len(REQUIRED_FEATURES):
            raise ValueError(f"LLM returned {len(values)} values, expected {len(REQUIRED_FEATURES)}.")
        
        extracted_data = dict(zip(REQUIRED_FEATURES, values))
        
        for feature in REQUIRED_FEATURES:
            value = extracted_data.get(feature, 'No').strip().capitalize()
            if feature not in ['Age', 'Gender']:
                extracted_data[feature] = 'Yes' if value == 'Yes' else 'No'
            elif feature == 'Gender':
                 extracted_data[feature] = 'Male' if value == 'Male' else 'Female'
            elif feature == 'Age':
                 if value == 'Not Mentioned': extracted_data[feature] = '0'
        try:
            extracted_data['Age'] = int(pd.to_numeric(extracted_data.get('Age', 0), errors='coerce'))
        except (ValueError, TypeError):
             extracted_data['Age'] = 0
        
        print("Successfully parsed features.", file=sys.stderr)
        return extracted_data

    except Exception as e:
        error_msg = f"LLM Error: {e}"
        print(error_msg, file=sys.stderr);
        return {"error": error_msg}


if __name__ == "__main__":
    results = {}
    if len(sys.argv) > 1:
        input_filepath = sys.argv[1]
        try:
            if not os.path.exists(input_filepath):
                 raise FileNotFoundError(f"Input file not found: {input_filepath}")
            
            file_extension = os.path.splitext(input_filepath)[1].lower()
            text_content = None
            
            if file_extension == '.csv':
                print(f"Reading CSV file directly: {input_filepath}", file=sys.stderr)
                df = pd.read_csv(input_filepath)
                if df.empty:
                    results['error'] = "Uploaded CSV file is empty."
                else:
                    results = df.iloc[0].to_dict()
                    if 'Age' in results: results['Age'] = int(results['Age'])
            
            elif file_extension == '.pdf':
                text_content = extract_text_from_pdf(input_filepath)
            elif file_extension == '.txt':
                 print(f"Reading text file: {input_filepath}", file=sys.stderr)
                 with open(input_filepath, 'r', encoding='utf-8') as f:
                     text_content = f.read()
            else:
                 results['error'] = "Unsupported file type. Please upload PDF, TXT, or CSV."
                 print(results['error'], file=sys.stderr)

            if text_content:
                 extracted_features = extract_features_from_text(text_content)
                 results = extracted_features
            elif 'error' not in results and file_extension not in ['.csv']:
                  results['error'] = "Could not extract text (e.g., empty or image-based PDF)."

        except FileNotFoundError as e: results['error'] = str(e)
        except Exception as e:
            results['error'] = f"Error processing file: {e}"
            print(traceback.format_exc(), file=sys.stderr)
    else:
        results['error'] = "No input file path provided to llm_extractor.py."

    print(json.dumps(results))