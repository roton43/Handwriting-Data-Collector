import os
import pandas as pd
import numpy as np
import shutil
from pathlib import Path
from tqdm import tqdm

# THE EXPANDED 15-MOMENT STAT ENGINE
def get_90_plus_stats(series, name):
    """Calculates 15 statistical descriptors per signal."""
    s = pd.Series(series).replace([np.inf, -np.inf], np.nan).dropna()
    
    # Filter out zeros for kinematic signals (Speed/Accel/Jerk)
    s = s[s > 0] if name in ['speed', 'accel', 'jerk', 'dist'] else s 
    
    if len(s) < 4: 
        return {f"feat_{name}_{k}": 0.0 for k in ['mean','std','min','max','range','median','skew','kurt','iqr','cv','q10','q25','q75','q90','var']}
    
    return {
        f"feat_{name}_mean": s.mean(),
        f"feat_{name}_std": s.std(),
        f"feat_{name}_var": s.var(),
        f"feat_{name}_min": s.min(),
        f"feat_{name}_max": s.max(),
        f"feat_{name}_range": s.max() - s.min(),
        f"feat_{name}_median": s.median(),
        f"feat_{name}_skew": s.skew(),
        f"feat_{name}_kurt": s.kurt(),
        f"feat_{name}_iqr": s.quantile(0.75) - s.quantile(0.25),
        f"feat_{name}_cv": s.std() / s.mean() if s.mean() != 0 else 0,
        f"feat_{name}_q10": s.quantile(0.10),
        f"feat_{name}_q25": s.quantile(0.25),
        f"feat_{name}_q75": s.quantile(0.75),
        f"feat_{name}_q90": s.quantile(0.90)
    }

def extract_aligned_92_features(df):
    """Extracts Kinematics (P>0) and Temporal/Air features (P=0)."""
    # Standardize column names
    df = df.rename(columns={'timestamp':'t','canvas_x':'x','canvas_y':'y','pressure':'p'})
    
    writing_df = df[df['p'] > 0].copy()
    air_df = df[df['p'] == 0].copy()
    
    # Kinematics Calculation
    dt = writing_df['t'].diff().replace(0, np.nan)
    dist = np.sqrt(writing_df['x'].diff()**2 + writing_df['y'].diff()**2)
    
    speed = dist / dt
    accel = speed.diff() / dt
    jerk = accel.diff() / dt
    
    # Geometric: Curvature
    dx, dy = writing_df['x'].diff(), writing_df['y'].diff()
    ddx, ddy = dx.diff(), dy.diff()
    curvature = (dx * ddy - dy * ddx) / (np.power(dx**2 + dy**2, 1.5) + 1e-9)

    all_feats = {}
    signals = {'speed': speed, 'accel': accel, 'jerk': jerk, 'pressure': writing_df['p'], 'curvature': curvature, 'dist': dist}
    
    for name, data in signals.items():
        all_feats.update(get_90_plus_stats(data, name))
    
    # Temporal Logic
    total_time = df['t'].iloc[-1] - df['t'].iloc[0] if len(df) > 1 else 1
    pauses = (df['p'] == 0).astype(int)
    all_feats['feat_air_break_count'] = pauses.diff().eq(1).sum()
    all_feats['feat_thinking_time_ratio'] = len(air_df) / len(df) if len(df) > 0 else 0
    all_feats['feat_total_writing_duration'] = total_time * (1 - all_feats['feat_thinking_time_ratio'])

    return all_feats

# UPDATED REGENERATE LOGIC (WITH METADATA)
def regenerate_aligned_dataset(root_dir, output_root):
    csv_out = os.path.join(output_root, 'aligned_csv')
    img_out = os.path.join(output_root, 'aligned_images')
    for d in [csv_out, img_out]: os.makedirs(d, exist_ok=True)

    master_records = []
    root_path = Path(root_dir)
    
    participants = [d for d in root_path.iterdir() if d.is_dir()]
    
    for p_folder in tqdm(participants, desc="Processing Participants"):
        p_id = p_folder.name
        csv_files = list(p_folder.rglob("*.csv"))
        
        for csv_path in csv_files:
            try:
                df = pd.read_csv(csv_path)
                
                # DYNAMIC METADATA EXTRACTION 
                # We identify columns that are NOT raw signals (t, x, y, p)
                # These are our metadata columns (Age, Gender, Task, etc.)
                exclude_cols = ['timestamp', 'canvas_x', 'canvas_y', 'pressure', 't', 'x', 'y', 'p']
                metadata = {col: df[col].iloc[0] for col in df.columns if col not in exclude_cols}
                
                # Specific identifiers for file naming
                task = str(metadata.get('task_label', 'unknown'))
                sid = str(metadata.get('session_id', '0'))
                ts_start = int(df['timestamp'].iloc[0])
                unique_name = f"{p_id}_S{sid}_{task}_{ts_start}"
                
                # FEATURE EXTRACTION
                feats = extract_aligned_92_features(df)
                
                # IMAGE ALIGNMENT
                img_matches = list(p_folder.rglob(f"*{task}*.png"))
                has_img = False
                if img_matches:
                    shutil.copy2(img_matches[0], os.path.join(img_out, f"{unique_name}.png"))
                    has_img = True
                
                # Save Enriched Individual CSV
                for f_name, f_val in feats.items(): 
                    df[f_name] = f_val
                df.to_csv(os.path.join(csv_out, f"{unique_name}.csv"), index=False)
                
                # MASTER REGISTRY CONSTRUCTION
                # Start with Participant ID and Unique ID
                entry = {'participant_folder': p_id, 'unique_id': unique_name, 'has_image': has_img}
                # Add all original metadata (Age, Gender, Task, Prompt, Condition, etc.)
                entry.update(metadata)
                # Add all 92+ engineered features
                entry.update(feats)
                
                master_records.append(entry)
                
            except Exception as e:
                print(f"Error in {csv_path}: {e}")
                continue

    # Final Master CSV Generation
    master_df = pd.DataFrame(master_records)
    
    # Reorder columns to put Metadata at the front for readability
    cols = list(master_df.columns)
    feat_cols = [c for c in cols if c.startswith('feat_')]
    meta_cols = [c for c in cols if c not in feat_cols]
    master_df = master_df[meta_cols + feat_cols]
    
    master_df.to_csv(os.path.join(output_root, 'master_feature_index.csv'), index=False)
    print(f"Success! Master CSV saved with {master_df.shape[1]} columns.")

if __name__ == "__main__":
    SOURCE = '/home/maverick/Desktop/Data_29/Data/Participants/'
    TARGET = '/home/maverick/Desktop/Data_29/Data/Merged_Data_29_V2/'
    regenerate_aligned_dataset(SOURCE, TARGET)