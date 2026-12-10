import csv
from pathlib import Path
import fitz
import numpy as np
import cv2
from PIL import Image, ImageEnhance, ImageFilter

def render_page(pdf_path,page_index,scale=2.5):
    doc=fitz.open(pdf_path)
    try:
        page=doc.load_page(page_index)
        pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        return pix,(pix.width,pix.height)
    finally:
        doc.close()

def enhance_crop(crop,brightness=1.0,contrast=1.25,sharpness=1.2,threshold=0,denoise=True):
    im=Image.fromarray(crop.astype('uint8'),'RGB')
    im=ImageEnhance.Brightness(im).enhance(max(.1,float(brightness)))
    im=ImageEnhance.Contrast(im).enhance(max(.1,float(contrast)))
    im=ImageEnhance.Sharpness(im).enhance(max(0,float(sharpness)))
    arr=np.array(im); gray=cv2.cvtColor(arr,cv2.COLOR_RGB2GRAY)
    if denoise: gray=cv2.fastNlMeansDenoising(gray,None,7,7,21)
    if threshold>0: gray=cv2.threshold(gray,int(threshold),255,cv2.THRESH_BINARY)[1]
    return gray

def crop_to_transparent(page_pix,rect,output_size=512,threshold=210,denoise=True,brightness=1.0,contrast=1.25,sharpness=1.2,binary=0):
    x0=max(0,int(rect.x())); y0=max(0,int(rect.y())); x1=min(page_pix.width,int(rect.x()+rect.width())); y1=min(page_pix.height,int(rect.y()+rect.height()))
    if x1<=x0 or y1<=y0:raise ValueError('裁剪框尺寸无效')
    arr=np.frombuffer(page_pix.samples,dtype=np.uint8).reshape(page_pix.height,page_pix.width,page_pix.n); crop=arr[y0:y1,x0:x1,:3].copy()
    gray=enhance_crop(crop,brightness,contrast,sharpness,binary,denoise)
    alpha=np.clip((threshold-gray)*255.0/max(threshold,1),0,255).astype(np.uint8)
    ys,xs=np.where(alpha>8); rgba=np.zeros((crop.shape[0],crop.shape[1],4),dtype=np.uint8)
    if len(xs):
        rgba[:,:,3]=alpha; rgba=rgba[ys.min():ys.max()+1,xs.min():xs.max()+1]
    im=Image.fromarray(rgba,'RGBA'); scale=min(output_size*.8/max(1,im.width),output_size*.8/max(1,im.height)); nw,nh=max(1,int(im.width*scale)),max(1,int(im.height*scale)); im=im.resize((nw,nh),Image.Resampling.LANCZOS)
    canvas=Image.new('RGBA',(output_size,output_size),(0,0,0,0)); canvas.alpha_composite(im,((output_size-nw)//2,(output_size-nh)//2)); return canvas

def export_crops(pdf_path,page_index,page_pix,rects,out_dir,char_id='',variant_group='',note='',start_index=1,brightness=1.0,contrast=1.25,sharpness=1.2,binary=0):
    out=Path(out_dir); png=out/'corpus_png'; maps=out/'maps'; png.mkdir(parents=True,exist_ok=True); maps.mkdir(parents=True,exist_ok=True); csvpath=maps/'crop_manifest.csv'
    stem=Path(pdf_path).stem; rows=[]
    for i,r in enumerate(rects,start_index):
        filename=f'{stem}+{page_index+1}+{i}.png'; img=crop_to_transparent(page_pix,r,brightness=brightness,contrast=contrast,sharpness=sharpness,binary=binary); img.save(png/filename)
        rows.append({'filename':filename,'char_id':char_id,'page':page_index+1,'x':round(r.x(),2),'y':round(r.y(),2),'w':round(r.width(),2),'h':round(r.height(),2),'variant_group':variant_group,'note':note})
    fields=['filename','char_id','page','x','y','w','h','variant_group','note']
    # 重复导出同一页时按文件名更新清单，避免 CSV 不断累积重复记录。
    merged={}
    if csvpath.exists():
        try:
            with csvpath.open('r',newline='',encoding='utf-8-sig') as f:
                for old in csv.DictReader(f):
                    if old.get('filename'): merged[old['filename']]=old
        except Exception:
            merged={}
    for row in rows: merged[row['filename']]=row
    with csvpath.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(merged.values())
    return png,csvpath,rows
