import os
import json
from PIL import Image
import imagehash
from collections import defaultdict

def get_all_image_paths_from_json(json_path, module_path):
    """
    Scans the questions.json file to find all unique image paths.
    """
    image_paths = set()
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            questions_data = json.load(f)
    except (IOError, json.JSONDecodeError) as e:
        print(f"Error reading {json_path}: {e}")
        return []

    for question in questions_data:
        # Check for question image
        if question.get('question_media_path'):
            image_paths.add(os.path.join(module_path, question['question_media_path']))

        # Check for explanation images
        for element in question.get('explanation_elements', []):
            if element.get('type') == 'image' and element.get('path'):
                image_paths.add(os.path.join(module_path, element['path']))
            # Also check for images associated with tables
            if element.get('type') == 'table_processed_vlm' and element.get('source_image_path'):
                 image_paths.add(os.path.join(module_path, element['source_image_path']))


    return list(image_paths)

def main():
    """
    Main function to test image hashing similarity for a specific module.
    """
    module_to_test = 'output_2'
    module_path = os.path.join('..', module_to_test)
    json_file_path = os.path.join(module_path, 'questions.json')
    log_file_path = 'hashing_log.txt'
    
    # --- A lower threshold means more strict similarity ---
    # 0: identical
    # 1-5: very similar
    # >10: different images
    SIMILARITY_THRESHOLD = 5

    print(f"--- Starting Image Hashing Test for module: {module_to_test} ---")
    
    all_images = get_all_image_paths_from_json(json_file_path, module_path)
    
    if not all_images:
        print("No images found to process. Exiting.")
        return

    print(f"Found {len(all_images)} unique image paths to analyze.")

    # --- Calculate all hashes ---
    image_hashes = {}
    for img_path in all_images:
        try:
            with Image.open(img_path) as img:
                img_hash = imagehash.phash(img)
                image_hashes[img_path] = img_hash
        except FileNotFoundError:
            print(f"Warning: Image file not found, skipping: {img_path}")
        except Exception as e:
            print(f"Warning: Could not process image {img_path}. Error: {e}")

    print(f"Successfully calculated {len(image_hashes)} hashes.")

    # --- Compare all hashes and group them into clean, non-overlapping sets ---
    log_lines = []
    image_paths_list = list(image_hashes.keys())
    
    # Use a Disjoint Set Union (DSU) or Union-Find algorithm for efficient clustering
    parent = {i: i for i in range(len(image_paths_list))}
    def find_set(v):
        if v == parent[v]:
            return v
        parent[v] = find_set(parent[v])
        return parent[v]
    def unite_sets(a, b):
        a = find_set(a)
        b = find_set(b)
        if a != b:
            parent[b] = a

    for i in range(len(image_paths_list)):
        for j in range(i + 1, len(image_paths_list)):
            path1 = image_paths_list[i]
            path2 = image_paths_list[j]
            hash1 = image_hashes[path1]
            hash2 = image_hashes[path2]
            distance = hash1 - hash2
            
            log_line = f"Comparing '{os.path.basename(path1)}' and '{os.path.basename(path2)}' -> Distance: {distance}"
            log_lines.append(log_line)
            
            if distance <= SIMILARITY_THRESHOLD:
                unite_sets(i, j)

    # --- Group images by their final parent set ---
    final_sets = defaultdict(list)
    for i in range(len(image_paths_list)):
        root = find_set(i)
        final_sets[root].append(image_paths_list[i])

    # Filter out single-image sets, as they are not duplicates
    duplicate_groups = [group for group in final_sets.values() if len(group) > 1]

    # --- Print results to console ---
    print("\n--- Similarity Test Results ---")
    if not duplicate_groups:
        print(f"No duplicate images found with a threshold of {SIMILARITY_THRESHOLD}.")
    else:
        print(f"Found {len(duplicate_groups)} sets of similar images (Threshold <= {SIMILARITY_THRESHOLD}):")
        for i, group in enumerate(duplicate_groups, 1):
            print(f"\nSet {i}:")
            for img_path in sorted(group):
                print(f"  - {os.path.basename(img_path)}")

    # --- Save detailed log file ---
    try:
        with open(log_file_path, 'w', encoding='utf-8') as f:
            f.write(f"Image Hashing Similarity Report for: {module_to_test}\n")
            f.write(f"Similarity Threshold: {SIMILARITY_THRESHOLD}\n")
            f.write("="*50 + "\n\n")
            f.write("\n".join(log_lines))
        print(f"\nDetailed comparison log saved to: {log_file_path}")
    except IOError as e:
        print(f"\nError: Could not write log file. Error: {e}")

    print("\n--- Test Finished ---")


if __name__ == "__main__":
    main()