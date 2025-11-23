from __future__ import annotations

from typing import Optional, Tuple
import os
from PIL import Image
import exifread
import piexif
import re
import numpy as np

# Try to import pytesseract, but make it optional
OCR_AVAILABLE = False
try:
    import pytesseract
    # Set Tesseract path if it's in the default Windows installation location
    import os
    default_tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.path.exists(default_tesseract_path):
        pytesseract.pytesseract.tesseract_cmd = default_tesseract_path
    
    # Check if Tesseract is actually installed and accessible
    try:
        pytesseract.get_tesseract_version()
        OCR_AVAILABLE = True
    except Exception:
        OCR_AVAILABLE = False
except ImportError:
    OCR_AVAILABLE = False


def _to_degrees(value):
    """Convert EXIF GPS coordinate to decimal degrees."""
    try:
        if hasattr(value, 'values'):
            # exifread format
            d = float(value.values[0].num) / float(value.values[0].den)
            m = float(value.values[1].num) / float(value.values[1].den)
            s = float(value.values[2].num) / float(value.values[2].den)
        else:
            # piexif format (tuple of tuples)
            d = float(value[0][0]) / float(value[0][1])
            m = float(value[1][0]) / float(value[1][1])
            s = float(value[2][0]) / float(value[2][1])
        return d + (m / 60.0) + (s / 3600.0)
    except Exception:
        return None


def extract_gps_from_image(image_path: str) -> Optional[Tuple[float, float]]:
    """Extract latitude and longitude from an image EXIF if present.
    
    Tries multiple methods:
    1. piexif (more reliable for modern images)
    2. exifread (fallback)
    3. PIL EXIF (fallback)

    Returns:
        (lat, lon) in decimal degrees or None if not available.
    """
    # Method 1: Try piexif (most reliable)
    try:
        exif_dict = piexif.load(image_path)
        gps_ifd = exif_dict.get("GPS")
        if gps_ifd:
            lat_data = gps_ifd.get(piexif.GPSIFD.GPSLatitude)
            lat_ref = gps_ifd.get(piexif.GPSIFD.GPSLatitudeRef)
            lon_data = gps_ifd.get(piexif.GPSIFD.GPSLongitude)
            lon_ref = gps_ifd.get(piexif.GPSIFD.GPSLongitudeRef)
            
            if lat_data and lat_ref and lon_data and lon_ref:
                lat = _to_degrees(lat_data)
                lon = _to_degrees(lon_data)
                
                if lat is not None and lon is not None:
                    # Apply reference direction
                    if lat_ref == b'S' or lat_ref == 'S':
                        lat = -lat
                    if lon_ref == b'W' or lon_ref == 'W':
                        lon = -lon
                    return lat, lon
    except Exception:
        pass
    
    # Method 2: Try exifread
    try:
        with open(image_path, "rb") as f:
            tags = exifread.process_file(f, details=False)
        gps_lat = tags.get("GPS GPSLatitude")
        gps_lat_ref = tags.get("GPS GPSLatitudeRef")
        gps_lon = tags.get("GPS GPSLongitude")
        gps_lon_ref = tags.get("GPS GPSLongitudeRef")

        if gps_lat and gps_lat_ref and gps_lon and gps_lon_ref:
            lat = _to_degrees(gps_lat)
            lon = _to_degrees(gps_lon)
            
            if lat is not None and lon is not None:
                # Apply reference direction
                lat_ref_str = str(gps_lat_ref.values) if hasattr(gps_lat_ref, 'values') else str(gps_lat_ref)
                lon_ref_str = str(gps_lon_ref.values) if hasattr(gps_lon_ref, 'values') else str(gps_lon_ref)
                
                if 'S' in lat_ref_str or 's' in lat_ref_str:
                    lat = -lat
                if 'W' in lon_ref_str or 'w' in lon_ref_str:
                    lon = -lon
                return lat, lon
    except Exception:
        pass
    
    # Method 3: Try PIL EXIF
    try:
        img = Image.open(image_path)
        exif_data = img._getexif()
        if exif_data:
            gps_info = exif_data.get(34853)  # GPS IFD tag
            if gps_info:
                lat_data = gps_info.get(2)  # GPSLatitude
                lat_ref = gps_info.get(1)  # GPSLatitudeRef
                lon_data = gps_info.get(4)  # GPSLongitude
                lon_ref = gps_info.get(3)  # GPSLongitudeRef
                
                if lat_data and lat_ref and lon_data and lon_ref:
                    lat = _to_degrees(lat_data)
                    lon = _to_degrees(lon_data)
                    
                    if lat is not None and lon is not None:
                        if lat_ref in ['S', b'S']:
                            lat = -lat
                        if lon_ref in ['W', b'W']:
                            lon = -lon
                        return lat, lon
    except Exception:
        pass
    
    # Method 4: Try extracting GPS from image metadata/description fields
    try:
        img = Image.open(image_path)
        # Check if GPS is in image info
        if hasattr(img, 'info'):
            info = img.info
            # Some apps store GPS in description or other metadata
            for key, value in info.items():
                if isinstance(value, str):
                    # Look for GPS patterns in metadata
                    gps_patterns = [
                        r'Lat\s+([+-]?\d+\.?\d*)[°\s]+Long\s+([+-]?\d+\.?\d*)',
                        r'([+-]?\d+\.?\d+)[°\s]*,\s*([+-]?\d+\.?\d+)',
                        r'Latitude[:\s]+([+-]?\d+\.?\d+)[°\s]*.*?Longitude[:\s]+([+-]?\d+\.?\d+)',
                    ]
                    for pattern in gps_patterns:
                        match = re.search(pattern, value, re.IGNORECASE)
                        if match:
                            lat = float(match.group(1))
                            lon = float(match.group(2))
                            if -90 <= lat <= 90 and -180 <= lon <= 180:
                                return lat, lon
    except Exception:
        pass
    
    # Method 5: Try extracting from filename or metadata (if GPS is in filename)
    try:
        # Some apps save GPS in filename like "IMG_20241115_225030_12.95753_77.588269.jpg"
        filename = os.path.basename(image_path)
        gps_pattern = r'([+-]?\d+\.?\d+)[_\-]([+-]?\d+\.?\d+)'
        match = re.search(gps_pattern, filename)
        if match:
            lat = float(match.group(1))
            lon = float(match.group(2))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
    except Exception:
        pass
    
    # Method 6: Try OCR to extract GPS from image overlay/text
    if OCR_AVAILABLE:
        try:
            img = Image.open(image_path)
            img_array = np.array(img)
            
            # Focus on bottom portion where GPS overlays are usually placed
            h, w = img_array.shape[:2]
            # Extract bottom 25% of image where GPS overlays typically appear
            bottom_region = img_array[int(h * 0.75):, :]
            bottom_img = Image.fromarray(bottom_region)
            
            # Enhance image for better OCR (convert to grayscale, increase contrast)
            if len(bottom_img.mode) > 1:
                bottom_img = bottom_img.convert('L')  # Convert to grayscale
            
            # Use OCR to extract text with multiple PSM modes
            ocr_text = ""
            for psm_mode in ['6', '11', '12']:  # Try different page segmentation modes
                try:
                    # Try without whitelist first for better accuracy
                    ocr_text = pytesseract.image_to_string(bottom_img, config=f'--psm {psm_mode}')
                    if ocr_text.strip():
                        break
                except Exception:
                    continue
            
            if not ocr_text.strip():
                # Try full image if bottom region didn't work
                try:
                    full_img = img.convert('L') if img.mode != 'L' else img
                    ocr_text = pytesseract.image_to_string(full_img, config='--psm 6')
                except Exception:
                    pass
            
            # Look for GPS patterns in OCR text
            # Pattern: "Lat 12.95753° Long 77.588269°" or "Latitude 12.95753 Longitude 77.588269"
            gps_patterns = [
                r'Lat\s+([+-]?\d+\.\d+)[°\s]*.*?Long\s+([+-]?\d+\.\d+)',  # "Lat 12.95753° Long 77.588269°"
                r'Lat\s+(\d+\.\d+)[°\s]*.*?Long\s+(\d+\.\d+)',  # Without +/-
                r'Latitude[:\s]+([+-]?\d+\.\d+)[°\s]*.*?Longitude[:\s]+([+-]?\d+\.\d+)',
                r'([+-]?\d+\.\d+)[°\s]*,\s*([+-]?\d+\.\d+)',  # "12.95753°, 77.588269°"
                r'(\d+\.\d+)[°\s]*\s+(\d+\.\d+)',  # Simple: "12.95753 77.588269"
                r'(\d+\.\d+)[°\s]*\s*,\s*(\d+\.\d+)',  # With comma: "12.95753, 77.588269"
                r'GPS[:\s]*.*?(\d+\.\d+)[°\s]*.*?(\d+\.\d+)',  # "GPS: 12.95753 77.588269"
            ]
            
            for pattern in gps_patterns:
                match = re.search(pattern, ocr_text, re.IGNORECASE | re.DOTALL)
                if match:
                    try:
                        lat = float(match.group(1))
                        lon = float(match.group(2))
                        # Validate coordinates (India is roughly 6-37°N, 68-97°E)
                        if 6 <= lat <= 37 and 68 <= lon <= 97:  # India bounds
                            return lat, lon
                        elif -90 <= lat <= 90 and -180 <= lon <= 180:  # Global bounds
                            return lat, lon
                    except (ValueError, IndexError):
                        continue
        except Exception as e:
            # OCR not available or failed, skip silently
            pass
    
    return None




