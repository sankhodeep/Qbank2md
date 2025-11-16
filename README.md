# AI-Powered Medical Quiz to Markdown Converter

## 1. Project Overview

This project is a sophisticated Python script designed to automate the conversion of medical quiz data from a structured JSON format into clean, well-formatted Markdown files. Its core purpose is to process questions, their associated media (images), and complex explanations, and generate human-readable documents.

The standout feature of this tool is its intelligent use of a multimodal AI (Google's Gemini) to generate context-aware descriptions for all images, ensuring the final Markdown is rich and descriptive. The system is built to be highly efficient, using advanced caching mechanisms to minimize redundant processing and API calls, thereby saving time and cost.

## 2. Key Features

-   **Interactive Module Selection**: The script prompts the user to specify which modules (e.g., `5, 10-16`) they wish to process in a given run.
-   **AI-Powered Image Analysis**: Leverages the `gemini-2.5-flash` model to generate high-quality descriptions for images. The AI is provided with the context of the associated medical question and options to produce highly relevant and accurate descriptions.
-   **Advanced AI Prompting**: Utilizes a detailed, rule-based prompt (`prompt.txt`) that instructs the AI on how to handle different types of images. For diagrams and flowcharts, it requests output in **Mermaid syntax** for structured, renderable diagrams.
-   **Intelligent Caching System (Long-Term Memory)**:
    -   **Perceptual Hashing for Images**: Uses the `imagehash` library (`phash`) to create a "perceptual hash" for each image. This allows the script to identify visually similar images even if they are not byte-for-byte identical (e.g., different compression or minor edits). It avoids re-calling the AI for images it has already processed in previous runs.
    -   **Image-Based Hashing for Tables**: Instead of relying on potentially inconsistent text data, the script uses the perceptual hash of a table's *source image* to identify duplicate tables. This is a highly robust method that is immune to minor OCR errors or formatting differences in the table's text data.
-   **Duplicate Content Prevention (Short-Term Memory)**: For each individual Markdown file being generated, the script maintains a temporary "checklist." This ensures that if the same image or table appears multiple times within a single module's explanation, it is only written to the final `.md` file once, preventing redundancy.
-   **Secure and Flexible Configuration**:
    -   API keys are managed securely through a `.env` file, which is excluded from version control via `.gitignore`.
    -   The script is designed to handle multiple API keys, automatically rotating to the next key if one fails or hits a rate limit.
-   **Robust Error Handling**: The script is built to handle common issues gracefully, such as missing files, JSON parsing errors, and API failures.

## 3. How to Use

Follow these steps to set up and run the project.

### Step 1: Setup and Installation

1.  **Clone the Repository**: Download and place the `markdown_generator` folder in your desired location.
2.  **Create a Virtual Environment** (Recommended):
    ```bash
    python -m venv venv
    source venv/bin/activate  # On Windows, use `venv\Scripts\activate`
    ```
3.  **Install Dependencies**: Install all the required Python libraries from the `requirements.txt` file.
    ```bash
    pip install -r requirements.txt
    ```

### Step 2: Configuration

1.  **Rename the Environment File**: In the `markdown_generator` directory, rename `.env.example` to `.env`.
2.  **Add Your API Keys**: Open the new `.env` file with a text editor. Replace the placeholder text with your actual Google API key(s). You can add multiple keys separated by commas.
    ```ini
    # Example:
    GOOGLE_API_KEYS="key_one,key_two,key_three"
    ```

### Step 3: Running the Script

1.  **Navigate to the Directory**: Open your terminal and navigate into the `markdown_generator` folder.
2.  **Execute the Main Script**: Run the `main.py` file.
    ```bash
    python main.py
    ```
3.  **Provide Input**: The script will prompt you to enter the module numbers you wish to process. You can provide single numbers or ranges.
    ```
    Enter the module numbers (e.g., 5, 10-16): 1, 5-7
    ```
4.  **Check the Output**: The script will process the selected modules and generate the corresponding `.md` files (e.g., `output_1.md`, `output_5.md`) in the `markdown_generator` directory.

## 4. Codebase Architecture: A Deep Dive

The project is organized into a modular and understandable structure. Here is a detailed breakdown of each file and its purpose.

### `main.py` - The Conductor

This is the main script that orchestrates the entire workflow. It acts as the "manager" that directs all the different parts of the system.

-   **`get_module_numbers()`**: A simple utility to get and parse the user's input from the command line.
-   **`find_valid_directories()`**: A safety check that ensures the `output_...` folders requested by the user actually exist before starting the process.
-   **`load_or_initialize_cache()` / `save_cache()`**: These two functions manage the project's **long-term memory**. They handle the reading and writing of the `image_cache.json` and `table_cache.json` files, ensuring that knowledge gained in one run is preserved for the next.
-   **`get_image_hash()`**: This is a core utility that takes an image file path and returns its perceptual hash (`phash`) as a string. This is the fundamental tool for all image-based comparisons.
-   **`convert_table_to_markdown()`**: A formatting utility that takes raw table data (a list of dictionaries) and converts it into a clean, properly formatted Markdown table string.
-   **`find_similar_image_in_cache()`**: This is the "smart checker" and one of the most important functions. It takes a new image hash and compares it against a cache of existing hashes. It uses the `IMAGE_SIMILARITY_THRESHOLD` (set to 5) to determine if a visually similar image already exists. It returns the *existing hash* if a match is found, otherwise `None`. This function is the key to all intelligent duplicate detection.
-   **`process_question()`**: This is the main "worker" function. It is responsible for building the complete Markdown string for a single question. Its logic is as follows:
    1.  It accepts the data for one question, the main caches, and the **short-term memory** checklists (`hashes_written_in_this_module`).
    2.  It processes the question text, options, and answer.
    3.  For any image or table, it first calculates the relevant hash (the image's own hash or the table's source image hash).
    4.  It uses `find_similar_image_in_cache` to check the **short-term memory**. If a similar item has already been written to this file, it stops and writes nothing.
    5.  If not, it then uses `find_similar_image_in_cache` again to check the **long-term memory** (`image_cache` or `table_cache`).
    6.  If a similar item is found in the long-term cache, it reuses the saved content (the AI description or the Markdown table).
    7.  If no similar item is found anywhere, it calls the `ai_helper` for a new description (for images) or converts the table text to Markdown, and then saves the new result to the long-term cache.
-   **`main()`**: The main execution block that ties everything together. It loads the caches, gets user input, and then loops through each requested module. For each module, it creates the empty **short-term memory** checklists and passes them down to the `process_question` function for each question. Finally, it saves the completed caches.

### `ai_helper.py` - The AI Specialist

This file isolates all logic related to communicating with the external AI API. This makes the code clean and easy to maintain.

-   It begins by loading the `GOOGLE_API_KEYS` from the `.env` file.
-   **`get_image_description_from_ai()`**: This is the sole function in the file.
    1.  It reads the master prompt from `prompt.txt`.
    2.  It formats this prompt by injecting the specific context (question text, options, and purpose).
    3.  It prepares the image file in the format required by the API.
    4.  It then enters a loop to try each available API key. It uses the modern `genai.Client` method to make a streaming API call to the `gemini-2.5-flash` model.
    5.  If a key fails, it waits a second and tries the next one.
    6.  If successful, it returns the clean text response from the AI. If all keys fail, it returns an error message.

### `test_hashing.py` - The Quality Assurance Tool

This is a standalone utility script for testing and validating the core perceptual hashing logic.

-   It scans a specified module (`output_1` by default) and gathers all unique image paths.
-   It calculates the `phash` for every image.
-   It then compares every image against every other image, calculating the "distance" between their hashes.
-   It uses a **Disjoint Set Union (DSU)** algorithm to efficiently group all visually similar images (where distance <= threshold) into clean, non-overlapping sets.
-   It prints a summary of the duplicate sets to the console and saves a detailed comparison log to `hashing_log.txt`.

### Configuration Files

-   **`.env` / `.env.example`**: Provides a secure and standard way to manage secret API keys.
-   **`.gitignore`**: Prevents the `.env` file and other temporary files from being committed to version control.
-   **`requirements.txt`**: A standard Python file that lists all project dependencies, allowing for easy one-step installation.
-   **`prompt.txt`**: The "brain" of the AI. This structured text file contains the detailed instructions that guide the AI's analysis and output format, including the crucial rule to use Mermaid syntax for diagrams.
-   **`image_cache.json` / `table_cache.json`**: These are the long-term memory files. They are simple JSON dictionaries where the key is the perceptual hash of an image and the value is the AI-generated description or the Markdown table string.
