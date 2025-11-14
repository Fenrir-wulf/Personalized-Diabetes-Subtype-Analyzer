<?php
session_start();
$output_data = null;
$error_message = '';
// !!! IMPORTANT: VERIFY THIS PATH to your main system Python 3 !!!
$python_path = "/opt/anaconda3/bin/python3"; 

function run_python_script($action, $filepath_or_log_type = null) {
    global $python_path, $error_message;
    $allowed_actions = ['initial_report', 'daily_log'];
    if (!in_array($action, $allowed_actions)) { $error_message = "Invalid action."; return null; }
    if (!file_exists($python_path) || !is_executable($python_path)) { $error_message = "Config Error: Python not found at '$python_path'."; return null; }
    $python_script_name = 'predict_web.py';
    if (!file_exists($python_script_name)) { $error_message = "Config Error: '$python_script_name' not found."; return null; }
    $arg1 = escapeshellarg($action);
    $arg2 = $filepath_or_log_type ? escapeshellarg($filepath_or_log_type) : "''";
    $command = escapeshellcmd($python_path . " " . $python_script_name) . " " . $arg1 . " " . $arg2 . " 2>&1";
    $raw_output = shell_exec($command);
    $decoded_output = null;
    if ($raw_output !== null && trim($raw_output) !== '') {
        $output_lines = explode("\n", trim($raw_output));
        $last_line = '';
        for ($i = count($output_lines) - 1; $i >= 0; $i--) { if (trim($output_lines[$i]) !== '') { $last_line = trim($output_lines[$i]); break; } }
        if ($last_line !== '') { $decoded_output = json_decode($last_line, true); }
        if (json_last_error() !== JSON_ERROR_NONE || !is_array($decoded_output)) {
             $error_message = "Error: Python script invalid output. Raw: <pre>" . htmlspecialchars($raw_output ?: 'No output') . "</pre>";
             error_log("Python Invalid JSON: Cmd='$command', Out='$raw_output', Last='$last_line', JSON Err='" . json_last_error_msg() . "'"); return null;
        }
        if (isset($decoded_output['error'])) {
             $error_message = "Script Error: " . htmlspecialchars($decoded_output['error']);
             error_log("Python Script Error: " . $decoded_output['error']); return null;
        }
    } else {
         $error_message = "Error: Failed to execute Python script. Command: $command";
         error_log("Python Execution Failed: Command='$command'"); return null;
    }
    return $decoded_output;
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $output_data = null; $error_message = '';
    $upload_dir = 'uploads/';
    if (!is_dir($upload_dir)) { if (!@mkdir($upload_dir, 0755, true) && !is_dir($upload_dir)) { $error_message = "Server Error: Cannot create uploads dir."; goto display_page; } }
    if (!is_writable($upload_dir)) { $error_message = "Server Error: Uploads dir not writable."; goto display_page; }

    if (isset($_POST['action']) && $_POST['action'] === 'daily_log') {
        $log_type = $_POST['log_type'] ?? 'unknown';
        $input_for_python = null;
        if (isset($_FILES['food_image']) && $_FILES['food_image']['error'] == UPLOAD_ERR_OK && $log_type == 'food_image') {
            $tmp_name = $_FILES['food_image']['tmp_name'];
            $safe_filename = preg_replace('/[^A-Za-z0-9_\-\.]/', '_', basename($_FILES['food_image']['name']));
            $file_extension = strtolower(pathinfo($safe_filename, PATHINFO_EXTENSION));
            $allowed_img_extensions = ['jpg', 'jpeg', 'png', 'webp'];
            if (in_array($file_extension, $allowed_img_extensions)) {
                $filename = uniqid('img_', true) . '.' . $file_extension;
                $filepath = $upload_dir . $filename;
                if (move_uploaded_file($tmp_name, $filepath)) { $input_for_python = $filepath; }
                else { $error_message = "Server Error: Could not save image file."; }
            } else { $error_message = "Input Error: Please upload a valid image file (jpg, png, webp)."; }
        } elseif ($log_type == 'food_image' && (!isset($_FILES['food_image']) || $_FILES['food_image']['error'] != UPLOAD_ERR_OK)) {
             $error_message = "Input Error: You clicked 'Log Meal Photo' but did not select an image.";
        }
        if (empty($error_message) && $input_for_python) {
            $output_data = run_python_script('daily_log', $input_for_python);
            if ($output_data && !isset($output_data['error'])) {
                $_SESSION['has_daily_update'] = true; $_SESSION['last_daily_update'] = $output_data; $_SESSION['last_log_time'] = time();
            } else { $_SESSION['has_daily_update'] = false; }
        } elseif (empty($error_message)) {
            $error_message = "Input Error: Please select a food image to log.";
        }
    } elseif (isset($_FILES['file']) && $_FILES['file']['error'] == UPLOAD_ERR_OK) {
        $tmp_name = $_FILES['file']['tmp_name'];
        $safe_filename = preg_replace('/[^A-Za-z0-9_\-\.]/', '_', basename($_FILES['file']['name']));
        $filename = uniqid('upload_', true) . '_' . $safe_filename;
        $filepath = $upload_dir . $filename;
        $allowed_extensions = ['csv', 'txt', 'pdf']; $file_extension = strtolower(pathinfo($filename, PATHINFO_EXTENSION));
        if (!in_array($file_extension, $allowed_extensions)) {
              $error_message = 'Input Error: Please upload a CSV, TXT, or PDF file.';
        } else {
             if (move_uploaded_file($tmp_name, $filepath)) {
                  $output_data = run_python_script('initial_report', $filepath);
                  if (file_exists($filepath)) { unlink($filepath); }
                  if ($output_data && !isset($output_data['error'])) {
                       $_SESSION['has_initial_report'] = true; $_SESSION['last_initial_report'] = $output_data;
                       $_SESSION['has_daily_update'] = false; unset($_SESSION['last_daily_update']);
                       $temp_image_path = $output_data['explanation_image'] ?? null;
                       if ($temp_image_path && file_exists($temp_image_path)) {
                            $unique_image_name = 'uploads/explanation_' . time() . '.png';
                            if (@rename($temp_image_path, $unique_image_name)) { $_SESSION['last_explanation_image'] = $unique_image_name; }
                            else { $_SESSION['last_explanation_image'] = null; error_log("Failed to move $temp_image_path"); }
                       } else { $_SESSION['last_explanation_image'] = null; }
                  } else { $_SESSION['has_initial_report'] = false; }
              } else { $error_message = 'Server Error: Could not save uploaded file.'; }
         }
    } elseif (isset($_POST['action']) && $_POST['action'] === 'reset') {
         session_unset(); session_destroy(); header("Location: index.php"); exit;
    } else { /* ... (rest of POST error handling) ... */ }
}

// --- CORRECTED STATE LOGIC ---
$fingerprint = $subtype = $report = $daily_update = $explanation_image = null;
if (isset($_SESSION['has_initial_report']) && $_SESSION['has_initial_report']) {
    $initial_report_data = $_SESSION['last_initial_report'] ?? null;
    $subtype = $initial_report_data['subtype'] ?? null;
    $report = $initial_report_data['report'] ?? null;
    $fingerprint = $initial_report_data['fingerprint'] ?? null;
    $explanation_image = $_SESSION['last_explanation_image'] ?? null;
    $daily_update = $_SESSION['last_daily_update'] ?? null;
}
if ($output_data && !$error_message) {
    if (isset($output_data['daily_update'])) {
        $daily_update = $output_data['daily_update'];
        $fingerprint = $daily_update['today_fingerprint'] ?? $fingerprint;
    } elseif (isset($output_data['fingerprint'])) {
        $fingerprint = $output_data['fingerprint'];
        $subtype = $output_data['subtype'] ?? null;
        $report = $output_data['report'] ?? null;
        $explanation_image = $_SESSION['last_explanation_image'] ?? null;
        $daily_update = null;
    }
}
// --- END LOGIC ---

display_page:
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Personalized Diabetes Monitor</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style> body { font-family: 'Inter', sans-serif; } .report-section { margin-bottom: 1.5rem; padding: 1.5rem; border: 1px solid #e2e8f0; border-radius: 0.5rem; background-color: #f8fafc; } .report-title { font-size: 1.25rem; font-weight: 600; margin-bottom: 1rem; color: #1e293b; text-align: center; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.75rem;} .report-content ul { list-style-type: disc; margin-left: 1.5rem; margin-top: 0.5rem; color: #475569;} .report-content li { margin-bottom: 0.35rem; } .report-content p { color: #475569; margin-bottom: 0.75rem; line-height: 1.6;} .report-content strong { color: #0f172a;} pre { background-color: #f1f5f9; padding: 1rem; border-radius: 0.375rem; white-space: pre-wrap; word-wrap: break-word; font-size: 0.9rem; color: #334155; margin-top: 0.5rem; border: 1px solid #e2e8f0;} .fingerprint-list { margin-top: 1rem; } .fingerprint-list li { margin-bottom: 0.75rem; display: flex; justify-content: space-between; align-items: center; font-size: 0.9rem;} .fingerprint-list .pathway-name { flex-basis: 45%; text-align: right; margin-right: 1rem; color: #475569;} .fingerprint-list .bar-container { flex-grow: 1; height: 12px; background-color: #e2e8f0; border-radius: 6px; overflow: hidden; margin: 0 0.5rem; } .fingerprint-list .bar { background-color: #3b82f6; height: 100%; border-radius: 6px; transition: width 0.3s ease-in-out;} .fingerprint-list .score { min-width: 45px; text-align: left; margin-left: 0.5rem; font-weight: 600; color: #1e293b;} #file-upload-label, #image-upload-label { transition: background-color 0.2s; } .reset-button { transition: color 0.2s; } .explanation-plot img { max-width: 100%; height: auto; margin-top: 1rem; border-radius: 0.375rem; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border: 1px solid #e2e8f0; } </style>
</head>
<body class="bg-gray-100 min-h-screen p-4 md:p-8">
    <div class="bg-white p-6 md:p-8 rounded-lg shadow-lg w-full max-w-5xl mx-auto">
        <h1 class="text-2xl md:text-3xl font-bold text-gray-800 mb-2 text-center">Personalized Diabetes Monitor</h1>
        <p class="text-gray-600 mb-6 text-center">Upload clinical data (PDF/TXT/CSV) for analysis, strategy, and daily tracking.</p>

        <?php if (!empty($error_message)): ?>
            <div class="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative mb-6" role="alert">
                <strong class="font-bold">Error:</strong> <span class="block sm:inline"><?= $error_message ?></span>
            </div>
        <?php endif; ?>

        <?php if (!isset($_SESSION['has_initial_report']) || !$_SESSION['has_initial_report']): ?>
        <div class="report-section">
            <h2 class="report-title">Step 1: Get Your Personalized Report</h2>
            <p class="text-gray-600 mb-4 text-center">Upload your clinical report (PDF, TXT, or CSV) for initial analysis.</p>
            <form action="index.php" method="post" enctype="multipart/form-data" class="space-y-4 max-w-md mx-auto">
                <div>
                    <label id="file-upload-label" for="file-upload" class="cursor-pointer bg-white border border-gray-300 rounded-lg px-4 py-3 w-full inline-block text-gray-500 hover:bg-gray-50 text-center">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-6 w-6 inline-block mr-2 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" /></svg>
                        <span id="file-name">Choose Clinical Report (PDF/TXT/CSV)...</span>
                        <input id="file-upload" name="file" type="file" class="sr-only" required accept=".csv, text/csv, .pdf, application/pdf, .txt, text/plain" onchange="updateFileName(this, 'file-name', 'Choose Clinical Report...')">
                    </label>
                </div>
                <button type="submit" class="w-full bg-blue-600 text-white font-semibold py-3 px-4 rounded-lg hover:bg-blue-700">Generate Initial Report</button>
            </form>
        </div>
         <?php else: ?>
         <div class="text-right mb-4">
             <form action="index.php" method="post" class="inline"> <input type="hidden" name="action" value="reset"> <button type="submit" class="text-sm text-red-600 hover:text-red-800 underline reset-button">Start Over</button> </form>
         </div>
        <?php endif; ?>

        <?php if (isset($_SESSION['has_initial_report']) && $_SESSION['has_initial_report']): ?>
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div>
                    <div class="report-section">
                        <h2 class="report-title">Pathway Fingerprint <?php echo ($daily_update && !$error_message ? '(Latest Update)' : '(Initial)'); ?></h2>
                        <?php if ($fingerprint): $numeric_scores = array_filter(array_values($fingerprint), 'is_numeric'); $max_score = !empty($numeric_scores) ? max(max($numeric_scores), 1.0) : 1.0; ?>
                        <ul class="fingerprint-list">
                            <?php foreach ($fingerprint as $pathway => $score): $numeric_score = is_numeric($score) ? floatval($score) : 0.0; $bar_width = max(1, min(100, ($numeric_score / $max_score) * 100)); ?>
                                <li> <span class="pathway-name"><?= htmlspecialchars($pathway) ?></span> <div class="bar-container"><div class="bar" style="width: <?= $bar_width ?>%;"></div></div> <span class="score"><?= number_format($numeric_score, 2) ?></span> </li>
                            <?php endforeach; ?>
                        </ul>
                        <?php else: ?> <p class="text-center text-gray-500">Fingerprint data unavailable.</p> <?php endif; ?>
                    </div>
                     
                     <div class="report-section daily-log">
                         <h2 class="report-title">Daily Lifestyle Log</h2>
                         <p class="text-gray-600 mb-4 text-center">Log your meal to track pathway trends.</p>
                         <form action="index.php" method="post" enctype="multipart/form-data" class="text-center space-y-4">
                             <input type="hidden" name="action" value="daily_log">
                             <input type="hidden" name="log_type" value="food_image"> <div>
                                <label id="image-upload-label" for="image-upload" class="cursor-pointer bg-white border border-gray-300 rounded-lg px-4 py-3 w-full inline-block text-gray-500 hover:bg-gray-50">
                                    <svg xmlns="http://www.w3.org/2000/svg" class="h-6 w-6 inline-block mr-2 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 019.07 4h5.86a2 2 0 011.664.89l.812 1.22A2 2 0 0019.07 7H20a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z" /><path stroke-linecap="round" stroke-linejoin="round" d="M15 13a3 3 0 11-6 0 3 3 0 016 0z" /></svg>
                                    <span id="image-file-name">Upload Meal Photo...</span>
                                    <input id="image-upload" name="food_image" type="file" class="sr-only" required accept="image/png, image/jpeg, image/webp" onchange="updateFileName(this, 'image-file-name', 'Upload Meal Photo...')">
                                </label>
                            </div>
                             <button type="submit" class="w-full bg-green-500 text-white font-semibold py-2 px-4 rounded-lg hover:bg-green-600">Log Meal Photo</button>
                         </form>
                     </div>
                     <?php if ($daily_update && !isset($daily_update['error'])): ?>
                    <div class="report-section mt-6">
                        <h2 class="report-title">Latest Daily Update</h2>
                        <p><strong>Food Logged:</strong> <?= htmlspecialchars(implode(', ', $daily_update['logged_items'] ?? ['N/A'])) ?></p>
                        
                        <?php 
                            $food_type = $daily_update['food_type'] ?? 'unknown';
                            $glycemic_impact = $daily_update['glycemic_impact'] ?? 'unknown';
                            $quick_add = $daily_update['quick_add_recommendation'] ?? 'N/A';
                            $smart_swap = $daily_update['smart_swap_recommendation'] ?? 'N/A';
                            
                            $impact_color = 'text-gray-700'; // Default
                            if ($glycemic_impact == 'high') $impact_color = 'text-red-600';
                            if ($glycemic_impact == 'low') $impact_color = 'text-green-600';
                        ?>
                        <p><strong>Meal Type:</strong> <span class="font-semibold"><?= htmlspecialchars(ucfirst($food_type)) ?></span></p>
                        <p><strong>Est. Glycemic Impact:</strong> <span class="font-semibold <?= $impact_color ?>"><?= htmlspecialchars(ucfirst($glycemic_impact)) ?></span></p>
                        
                        <div class="mt-4 p-4 bg-blue-50 border border-blue-200 rounded-lg">
                            <p class="font-semibold text-blue-800">💡 Quick Add:</p>
                            <p class="text-blue-700"><?= htmlspecialchars($quick_add) ?></p>
                        </div>
                        <div class="mt-2 p-4 bg-green-50 border border-green-200 rounded-lg">
                            <p class="font-semibold text-green-800">🌱 Smart Swap:</p>
                            <p class="text-green-700"><?= htmlspecialchars($smart_swap) ?></p>
                        </div>
                        <p class="mt-4"><strong>Trend Analysis:</strong></p>
                        <pre><?= htmlspecialchars($daily_update['trend_analysis'] ?? 'N/A') ?></pre>
                    </div>
                    <?php elseif (isset($daily_update['error'])): ?>
                     <div class="report-section mt-6 bg-yellow-100 border border-yellow-300 text-yellow-800 p-4 rounded-lg"> <h2 class="report-title">Daily Update Note</h2> <p><?= htmlspecialchars($daily_update['error']) ?></p> </div>
                    <?php endif; ?>
                </div>
                <div>
                     <?php if ($subtype && $subtype === 'Low Risk Profile'): ?>
                         <div class="report-section"> <h2 class="report-title">Predicted Subtype</h2> <p class="font-semibold text-lg text-center text-green-700">Low Risk Profile</p> </div>
                         <div class="report-section report-content"> <h2 class="report-title">Health Strategy Report</h2>
                            <?php $report_data = $report; ?>
                             <?php if ($report_data && !isset($report_data['error'])): ?>
                                <p><strong>Description:</strong> <?= htmlspecialchars($report_data['description'] ?? 'N/A') ?></p><br>
                                <p><strong>Recommendations:</strong></p> <ul><?php foreach ($report_data['therapeutic_strategy'] ?? [] as $item): ?><li><?= htmlspecialchars($item) ?></li><?php endforeach; ?></ul><br>
                                <p><strong>Future Complication Risk:</strong> <?= htmlspecialchars($report_data['primary_future_complication_risk'] ?? 'N/A') ?></p><br>
                                <p><strong>Symptoms to Monitor:</strong></p> <ul><?php foreach ($report_data['primary_symptoms_to_watch'] ?? [] as $item): ?><li><?= htmlspecialchars($item) ?></li><?php endforeach; ?></ul> <br>
                                <p class="text-sm text-gray-500"><?= htmlspecialchars($report_data['disclaimer'] ?? '') ?></p>
                             <?php else: ?> <p class="text-red-600"><?= htmlspecialchars($report_data['error'] ?? 'Could not generate report details.') ?></p> <?php endif; ?>
                         </div>
                     <?php elseif ($subtype && $report && !isset($report['error'])): ?>
                         <div class="report-section"> <h2 class="report-title">Predicted Diabetes Subtype</h2> <p class="font-semibold text-xl text-center text-indigo-700"><?= htmlspecialchars($subtype) ?></p> </div>
                         <div class="report-section report-content"> <h2 class="report-title">Personalized Health Strategy Report</h2>
                            <p><strong>Description:</strong> <?= htmlspecialchars($report['description'] ?? 'N/A') ?></p><br>
                            <p><strong>Recommended Therapeutic Strategy:</strong></p> <ul><?php foreach ($report['therapeutic_strategy'] ?? [] as $item): ?><li><?= htmlspecialchars($item) ?></li><?php endforeach; ?></ul><br>
                            <p><strong>Primary Future Complication Risk:</strong> <?= htmlspecialchars($report['primary_future_complication_risk'] ?? 'N/A') ?></p><br>
                            <p><strong>Early-Warning Symptoms (Primary Risk):</strong></p> <ul><?php foreach ($report['primary_symptoms_to_watch'] ?? [] as $item): ?><li><?= htmlspecialchars($item) ?></li><?php endforeach; ?></ul> <br>
                             <?php if (!empty($report['other_potential_complications']) && !empty($report['other_symptoms_to_watch'])): ?>
                                <p><strong>Symptoms for Other Potential Complications:</strong></p>
                                <?php foreach ($report['other_symptoms_to_watch'] as $comp => $symptoms): ?>
                                    <p class="ml-4 mt-2"><em><?= htmlspecialchars($comp) ?>:</em></p>
                                    <ul class="ml-8"><?php foreach ($symptoms ?? [] as $item): ?><li><?= htmlspecialchars($item) ?></li><?php endforeach; ?></ul>
                                <?php endforeach; ?><br>
                             <?php endif; ?>
                            <p class="text-sm text-gray-500"><?= htmlspecialchars($report['disclaimer'] ?? '') ?></p>
                         </div>
                        <?php if ($explanation_image && file_exists($explanation_image)): ?>
                        <div class="report-section explanation-plot mt-6"> <h2 class="report-title">Prediction Explanation (Initial Report)</h2> <p class="text-center text-gray-600 mb-4">Top factors influencing your primary pathway score.</p> <img src="<?= htmlspecialchars($explanation_image) ?>?t=<?= time() ?>" alt="Prediction Explanation Plot" class="mx-auto"> </div>
                        <?php elseif($explanation_image): ?>
                         <div class="report-section mt-6 bg-yellow-100 text-yellow-800 p-4 rounded-lg"> <p>Explanation plot image ('<?= htmlspecialchars($explanation_image) ?>') not found.</p> </div>
                        <?php endif; ?>
                        <?php elseif (isset($report['error'])): ?>
                      <div class="report-section bg-red-100 border border-red-400 text-red-700 p-4 rounded-lg"> <h2 class="report-title">Report Error</h2> <p><?= htmlspecialchars($report['error']) ?></p> </div>
                     <?php elseif (isset($_SESSION['has_initial_report']) && $_SESSION['has_initial_report']): ?>
                      <div class="report-section text-center text-gray-500"> <p>Report data could not be generated.</p> </div>
                     <?php endif; ?>
                </div>
            </div>
        <?php endif; ?>
    </div>
    <script>
        function updateFileName(input, spanId, defaultText = 'Choose Clinical Report (PDF/TXT/CSV)...') {
            const fileNameSpan = document.getElementById(spanId);
            if (input.files.length > 0) { fileNameSpan.textContent = input.files[0].name; }
            else { fileNameSpan.textContent = defaultText; }
        }
    </script>
</body>
</html>