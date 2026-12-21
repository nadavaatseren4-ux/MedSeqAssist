import os, json, subprocess, tempfile, urllib.request, shutil, sys, hashlib, gc
import cv2, numpy as np, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt, nibabel as nib
from matplotlib.colors import to_rgb

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.environ.get('MEDSEG_MODELS', os.path.join(HERE, 'models'))
URL = 'https://media.githubusercontent.com/media/nadavaatseren4-ux/MedSeqAssist/main/models/'
NAMES = json.load(open(os.path.join(HERE, 'results', 'names.json'), encoding='utf8'))
S = 256
_cache = {}
CLOUD_ONNX = bool(os.environ.get('MEDSEG_ONNX_DIR'))
if not CLOUD_ONNX:
    import torch, segmentation_models_pytorch as smp
    DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

ORGAN_COLORS = ['#f5a623', '#2ac17b', '#377dff', '#8b5cf6', '#17c9d4', '#f472b6', '#a3e635', '#fb7185', '#22c55e', '#60a5fa', '#e879f9', '#14b8a6', '#facc15', '#f97316', '#818cf8', '#84cc16', '#06b6d4', '#c084fc', '#4ade80', '#fda4af', '#38bdf8', '#eab308', '#34d399', '#fb923c', '#a78bfa']
FIND_COLORS = ['#ffd23f', '#3ddc5a', '#3fe0e8', '#ff9f1c', '#b8f23f', '#ff5fa2', '#ffe9a8', '#5cf2c4', '#f2a65a', '#7cc7ff', '#e070ff', '#ff7b5c', '#c8ff7a']
BG = '#0d1526'


def dark(c, k=0.42):
    return tuple(np.array(to_rgb(c)) * k)


def fill(ax, m, c, a):
    rgba = np.zeros(m.shape + (4,))
    rgba[..., :3] = to_rgb(c)
    rgba[..., 3] = m * a
    ax.imshow(rgba)


def glow(ax, m, c, lw=2.5):
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for q in cs:
        if len(q) < 20:
            continue
        q = np.vstack([q[:, 0], q[:1, 0]])
        ax.plot(q[:, 0], q[:, 1], color=c, lw=lw, alpha=.9, solid_capstyle='round')


def inside(m):
    n, cc, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n < 2:
        return None
    big = (cc == 1 + st[1:, cv2.CC_STAT_AREA].argmax()).astype(np.uint8)
    dt = cv2.distanceTransform(np.pad(big, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    y, x = np.unravel_index(dt.argmax(), dt.shape)
    return x, y


def where(m, organs, attach):
    ov = [(m & o['mask']).sum() for o in organs]
    near = ''
    if not ov or max(ov) < 0.3 * m.sum():
        k = max(3, m.shape[0] // 40)
        grown = cv2.dilate(m.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        ov = [(grown & o['mask']).sum() for o in organs]
        if not ov or max(ov) == 0:
            return 'эрхтний гадна', None
        near = ' орчим'
    j = int(np.argmax(ov))
    o = organs[j]
    if j == attach:
        return o['mn'], j
    ys = np.where(o['mask'])[0]
    y = np.where(m)[0].mean()
    part = o.get('parts', ['дээд', 'дунд', 'доод'])[min(max(int(3 * (y - ys.min()) / (ys.max() - ys.min() + 1)), 0), 2)]
    return f"{o['mn']}{near}, {part} хэсэг", j


def callout(ax, xy, xyt, text, c, side, fs=10):
    ax.annotate(text, xy=xy, xytext=xyt, ha='left' if side == 0 else 'right', va='center', fontsize=fs, color='white',
                linespacing=1.3,
                bbox=dict(boxstyle='square,pad=0.4', fc='black', ec=c, lw=1, alpha=.6),
                arrowprops=dict(arrowstyle='-', color=c, lw=1, alpha=.9, shrinkA=0, shrinkB=0, relpos=(1, .5) if side == 0 else (0, .5)))
    ax.plot(*xy, 'o', ms=4, color=c)


def findings(lab, prob, organs, labels, attach):
    out = []
    for k in range(1, len(labels) + 1):
        m = lab == k
        if m.sum() < lab.size // 1500:
            continue
        loc, j = where(m, organs, attach.get(k))
        out.append({'k': k, 'mn': labels[k - 1][0], 'en': labels[k - 1][1], 'score': round(float(prob[k][m].mean()), 2), 'where': loc,
                    'organ_pct': round(100 * float((m & organs[j]['mask']).sum()) / max(float(organs[j]['mask'].sum()), 1), 1) if j is not None else None,
                    'attached': attach.get(k) is not None and j == attach.get(k), 'mask': m})
    return sorted(out, key=lambda f: -f['score'])[:5]


def render(img, organs, lab, prob, labels, path, title, attach={}):
    H, W = img.shape
    fs = findings(lab, prob, organs, labels, attach)
    for j, o in enumerate(organs):
        o['color'] = ORGAN_COLORS[j % len(ORGAN_COLORS)]
    title = title.split(' (')[0]
    fig = plt.figure(figsize=(20.2, 10 * H / W), facecolor=BG)
    ai = fig.add_axes([0, 0, 10 / 20.2, 1])
    ai.imshow(img, cmap='gray')
    ai.axis('off')
    ai.text(W / 2, 0.012 * H, f'{title} — оролтын зураг', ha='center', va='top', fontsize=12, color='white',
            bbox=dict(boxstyle='square,pad=0.3', fc='black', ec='none', alpha=.5))
    ax = fig.add_axes([10.2 / 20.2, 0, 10 / 20.2, 1])
    ax.imshow(img, cmap='gray')
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis('off')
    busy = np.zeros((H, W), bool)
    k = max(3, H // 17)
    for f in fs:
        busy |= cv2.dilate(f['mask'].astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    for o in organs:
        fill(ax, o['mask'], o['color'], o.get('alpha', .1))
        glow(ax, o['mask'], o['color'], 1.2)
    for f in fs:
        if f['attached']:
            continue
        c = FIND_COLORS[(f['k'] - 1) % len(FIND_COLORS)]
        fill(ax, f['mask'], c, .35)
        glow(ax, f['mask'], c, 1.2)
    items = []
    labelled_organs = set(sorted(range(len(organs)), key=lambda j: -organs[j]['mask'].sum())[:8])
    for j, o in enumerate(organs):
        att = [f for f in fs if f['attached'] and attach.get(f['k']) == j]
        if att:
            text = o['mn'] + ''.join(f"\n{f['mn']}\nзагварын оноо: {f['score']:.2f}" for f in att)
            ax.text(*inside(o['mask']), text, ha='center', va='center', fontsize=10, color='white', linespacing=1.3,
                    bbox=dict(boxstyle='square,pad=0.4', fc='black', ec=o['color'], lw=1, alpha=.6))
            continue
        if j not in labelled_organs:
            continue
        m = o['mask'] & ~busy
        xy = inside(m) if m.sum() > 50 else inside(o['mask'])
        if xy is not None:
            items.append((xy, o['mn'], o['color'], 9))
    for f in fs:
        if not f['attached']:
            items.append((inside(f['mask']), f"{f['mn']}\n{f['where']}\nзагварын оноо: {f['score']:.2f}",
                          FIND_COLORS[(f['k'] - 1) % len(FIND_COLORS)], 10))
    sides = {0: [], 1: []}
    for it in items:
        sides[0 if it[0][0] < W / 2 else 1].append(it)
    while abs(len(sides[0]) - len(sides[1])) > 2:
        a_, b_ = (0, 1) if len(sides[0]) > len(sides[1]) else (1, 0)
        sides[a_].sort(key=lambda it: abs(it[0][0] - W / 2))
        sides[b_].append(sides[a_].pop(0))
    for side, its in sides.items():
        its.sort(key=lambda it: it[0][1])
        hs = [(t.count('\n') + 1) * 0.03 * H + 0.03 * H for _, t, _, _ in its]
        pos = [min(max(it[0][1], 0.07 * H + h / 2), 0.93 * H - h / 2) for it, h in zip(its, hs)]
        for i in range(1, len(pos)):
            pos[i] = max(pos[i], pos[i - 1] + (hs[i] + hs[i - 1]) / 2)
        if pos and pos[-1] > 0.93 * H - hs[-1] / 2:
            pos[-1] = 0.93 * H - hs[-1] / 2
            for i in range(len(pos) - 2, -1, -1):
                pos[i] = min(pos[i], pos[i + 1] - (hs[i] + hs[i + 1]) / 2)
        for (xy, t, c, f_), y in zip(its, pos):
            callout(ax, xy, (0.025 * W if side == 0 else 0.975 * W, y), t, c, side, f_)
    ax.text(W / 2, 0.012 * H, 'AI сегментацийн үр дүн', ha='center', va='top', fontsize=12, color='white',
            bbox=dict(boxstyle='square,pad=0.3', fc='black', ec='none', alpha=.5))
    ax.text(W / 2, 0.988 * H, 'AI туслах систем — эцсийн оношийг эмч тавина', ha='center', va='bottom', fontsize=8.5, color='#c8d0e0',
            bbox=dict(boxstyle='round,pad=0.3', fc=BG, ec='none', alpha=.6))

    fig.savefig(path, dpi=110, facecolor=BG)
    plt.close(fig)
    folder = os.path.dirname(os.path.abspath(path))
    source = np.clip(img, 0, 255).astype(np.uint8)
    gray_rgb = np.repeat(source[..., None], 3, axis=2)
    organ_rgb = np.zeros((H, W, 3), dtype=np.uint8)
    lesion_rgb = np.zeros((H, W, 3), dtype=np.uint8)
    for j, o in enumerate(organs):
        color = o.get('color') or ORGAN_COLORS[j % len(ORGAN_COLORS)]
        organ_rgb[o['mask']] = (np.asarray(to_rgb(color)) * 255).astype(np.uint8)
    for f in fs:
        lesion_rgb[f['mask']] = (np.asarray(to_rgb(FIND_COLORS[(f['k'] - 1) % len(FIND_COLORS)])) * 255).astype(np.uint8)
    blended = (gray_rgb.astype(np.float32) * .64 + organ_rgb.astype(np.float32) * .36).clip(0, 255).astype(np.uint8)
    lesion_pixels = lesion_rgb.any(axis=2)
    blended[lesion_pixels] = (gray_rgb[lesion_pixels].astype(np.float32) * .5 +
                              lesion_rgb[lesion_pixels].astype(np.float32) * .5).clip(0, 255).astype(np.uint8)
    cv2.imwrite(os.path.join(folder, 'viewer_original.png'), source)
    cv2.imwrite(os.path.join(folder, 'organ_mask.png'), cv2.cvtColor(organ_rgb, cv2.COLOR_RGB2BGR))
    cv2.imwrite(os.path.join(folder, 'lesion_mask.png'), cv2.cvtColor(lesion_rgb, cv2.COLOR_RGB2BGR))
    cv2.imwrite(os.path.join(folder, 'overlay.png'), cv2.cvtColor(blended, cv2.COLOR_RGB2BGR))
    return [{k: v for k, v in f.items() if k not in ('mask', 'k', 'attached')} for f in fs]


MN = {'Atelectasis': 'Уушги агшилт', 'Calcification': 'Шохойжилт', 'Cardiomegaly': 'Томрол', 'Consolidation': 'Нягтрал (хатгалгаа)',
      'Diffuse Nodule': 'Тархмал зангилаа', 'Effusion': 'Гялтангийн шингэн', 'Emphysema': 'Эмфизем', 'Fibrosis': 'Фиброз',
      'Fracture': 'Ясны хугарал', 'Mass': 'Хавдар (масс)', 'Nodule': 'Зангилаа', 'Pleural Thickening': 'Гялтан зузаарал', 'Pneumothorax': 'Пневмоторакс',
      'HeadNeckCancer': ('Толгой-хүзүүний хавдар', 'Head & neck cancer'), 'EsophagusCancer': ('Улаан хоолойн хавдар', 'Esophageal cancer'),
      'LungCancer': ('Уушгины хавдар', 'Lung cancer'), 'LiverCancer': ('Элэгний хавдар', 'Liver cancer'),
      'AdrenalCancer': ('Бөөрний дээд булчирхайн хавдар', 'Adrenal cancer'), 'PancreaticCancer': ('Нойр булчирхайн хавдар', 'Pancreatic cancer'),
      'ColonCancer': ('Бүдүүн гэдэсний хавдар', 'Colon cancer'), 'EndometrialCancer': ('Умайн хавдар', 'Endometrial cancer'),
      'WholeBody': ('Хавдар', 'Tumor')}
CT_ORGANS = [((1,), 'Дэлүү', 'Spleen'), ((2,), 'Баруун бөөр', 'Right kidney'), ((3,), 'Зүүн бөөр', 'Left kidney'),
             ((4,), 'Цөсний хүүдий', 'Gallbladder'), ((5,), 'Элэг', 'Liver'), ((6,), 'Ходоод', 'Stomach'), ((7,), 'Нойр булчирхай', 'Pancreas'),
             ((8,), 'Баруун бөөрний дээд булчирхай', 'Right adrenal'), ((9,), 'Зүүн бөөрний дээд булчирхай', 'Left adrenal'),
             ((10, 11), 'Зүүн уушги', 'Left lung'), ((12, 13, 14), 'Баруун уушги', 'Right lung'), ((15,), 'Улаан хоолой', 'Esophagus'),
             ((16,), 'Цагаан мөгөөрсөн хоолой', 'Trachea'), ((17,), 'Бамбай булчирхай', 'Thyroid'), ((18,), 'Нарийн гэдэс', 'Small bowel'),
             ((19,), 'Арван хоёрхуруу гэдэс', 'Duodenum'), ((20,), 'Бүдүүн гэдэс', 'Colon'), ((21,), 'Давсаг', 'Urinary bladder'),
             ((22,), 'Түрүү булчирхай', 'Prostate'), ((51,), 'Зүрх', 'Heart'), ((52,), 'Гол судас', 'Aorta'), ((90,), 'Тархи', 'Brain'),
             ((91,), 'Гавлын яс', 'Skull')]

ЭРХТНҮҮД = {'элэг': (5,), 'уушги': (10, 11, 12, 13, 14), 'нойр булчирхай': (7,), 'бүдүүн гэдэс': (20,), 'улаан хоолой': (15,),
            'бөөрний дээд булчирхай': (8, 9), 'бөөр': (2, 3), 'дэлүү': (1,), 'ходоод': (6,), 'давсаг': (21,), 'толгой хүзүү': (91,)}




def gray(img):
    img = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(img.astype(np.uint8), (S, S))


def small(m):
    return cv2.resize(m.astype(np.uint8), (S, S), interpolation=cv2.INTER_NEAREST)


def model(name):
    if CLOUD_ONNX:
        return name
    if name not in _cache:
        f = os.path.join(MODELS, f'unet_{name}_mc_guided.pt')
        # Git LFS checkouts may contain a 130-byte metadata pointer, not weights.
        # Fail clearly rather than attempting unsafe loads or silently using a different model.
        if not os.path.isfile(f) or os.path.getsize(f) < 1024 * 1024:
            expected_hash = None
            expected_size = None
            if os.path.isfile(f):
                with open(f, 'r', encoding='ascii') as pointer:
                    meta = pointer.read(512)
                if not meta.startswith('version https://git-lfs.github.com/spec/v1'):
                    raise RuntimeError('ML model file is invalid: ' + os.path.basename(f))
                for line in meta.splitlines():
                    if line.startswith('oid sha256:'):
                        expected_hash = line.split(':', 1)[1].strip()
                    elif line.startswith('size '):
                        expected_size = int(line.split()[1])
            if not expected_hash or not expected_size:
                raise RuntimeError('ML model weights are missing. Run git lfs pull in the source repository.')
            os.makedirs(MODELS, exist_ok=True)
            part = f + '.part'
            try:
                with urllib.request.urlopen(URL + os.path.basename(f), timeout=60) as source, open(part, 'wb') as target:
                    digest = hashlib.sha256()
                    size = 0
                    while chunk := source.read(1024 * 1024):
                        size += len(chunk)
                        if size > expected_size:
                            raise RuntimeError('Model download size is invalid.')
                        digest.update(chunk)
                        target.write(chunk)
                if size != expected_size or digest.hexdigest() != expected_hash:
                    raise RuntimeError('ML weights failed the Git LFS integrity check.')
                os.replace(part, f)
            finally:
                if os.path.exists(part):
                    os.remove(part)
        # Evict earlier networks before loading weights to reduce peak memory.
        _cache.clear()
        gc.collect()
        m = smp.Unet('resnet34', encoder_weights=None, in_channels=2, classes=len(NAMES[name]) + 1)
        weights = torch.load(f, map_location='cpu', weights_only=True)
        m.load_state_dict(weights)
        del weights
        _cache[name] = m.to(DEVICE).eval()
        gc.collect()
    return _cache[name]


def load_all():
    for k in ('xray', 'ct', 'mri', 'us'):
        model(k)


def predict(m, x, o, size):
    if CLOUD_ONNX:
        from onnx_runtime import predict_unet
        return predict_unet(m, x, o, size)
    t = torch.tensor(np.stack([x / 255, o])[None], dtype=torch.float32, device=DEVICE)
    with torch.inference_mode():
        p = torch.nn.functional.interpolate(m(t).softmax(1), size, mode='bilinear')[0].cpu().numpy()
    return p.argmax(0), p


def merge(lab, p):
    n, cc = cv2.connectedComponents((lab > 0).astype(np.uint8))
    out = lab.copy()
    for c in range(1, n):
        m = cc == c
        out[m] = 1 + p[1:, m].sum(1).argmax()
    return out


def biggest(m):
    n, cc, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n < 2:
        return m > 0
    b = (cc == 1 + st[1:, cv2.CC_STAT_AREA].argmax()).astype(np.uint8)
    cs, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(b, cs, -1, 1, -1)
    return b > 0


def cloud_scale(img):
    if CLOUD_ONNX and max(img.shape) > 1024:
        H,W=img.shape
        scale=1024/max(H,W)
        return cv2.resize(img,(max(1,round(W*scale)),max(1,round(H*scale))),interpolation=cv2.INTER_AREA)
    return img

def read2d(path):
    if path.lower().endswith('.dcm'):
        import pydicom
        ds = pydicom.dcmread(path)
        if CLOUD_ONNX and int(ds.Rows)*int(ds.Columns)*int(getattr(ds,'NumberOfFrames',1)) > 16_000_000:
            raise ValueError('Онлайн туршилтад DICOM-ийн нийт пиксел 16 сая хүртэл байна.')
        img = np.asarray(ds.pixel_array)
        if img.ndim > 2:
            img = img[img.shape[0] // 2]
        img = img.astype(np.float32) * float(getattr(ds, 'RescaleSlope', 1)) + float(getattr(ds, 'RescaleIntercept', 0))
        center, width = getattr(ds, 'WindowCenter', None), getattr(ds, 'WindowWidth', None)
        if center is not None and width is not None:
            center = float(center[0] if isinstance(center, (list, tuple)) else center)
            width = max(float(width[0] if isinstance(width, (list, tuple)) else width), 1)
            low, high = center - width / 2, center + width / 2
        else:
            low, high = np.percentile(img, (1, 99))
        img = np.clip((img - low) / max(high - low, 1) * 255, 0, 255).astype(np.uint8)
        if getattr(ds, 'PhotometricInterpretation', '') == 'MONOCHROME1':
            img = 255 - img
        return cloud_scale(img)
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as source:
            if CLOUD_ONNX and source.width*source.height > 16_000_000:
                raise ValueError('Онлайн туршилтад зураг 16 сая пикселээс бага байна.')
            source = ImageOps.exif_transpose(source)
            if getattr(source, 'n_frames', 1) > 1:
                source.seek(source.n_frames // 2)
            img = np.asarray(source.convert('L')).astype(np.float32)
    except Exception as exc:
        raise ValueError('Image could not be read. Supported formats: PNG, JPG, BMP, TIFF, WebP, DICOM.') from exc
    low, high = float(img.min()), float(img.max())
    return cloud_scale((255 * (img - low) / max(high - low, 1)).astype(np.uint8))

def xray_organs(img, guide_path=None):
    if guide_path:
        from PIL import Image
        with Image.open(guide_path) as guide:
            if guide.width*guide.height > 16_000_000:
                raise ValueError('Эрхтний маск хэт том байна.')
            raw=np.asarray(guide)
        if raw.ndim!=2 or not np.isin(raw,(0,1,2,3)).all():
            raise ValueError('Рентгенийн маск: нэг сувагтай PNG, 0=дэвсгэр, 1=баруун уушги, 2=зүүн уушги, 3=зүрх.')
        if abs(raw.shape[1]/raw.shape[0]-img.shape[1]/img.shape[0]) > .02:
            raise ValueError('Рентген ба эрхтний маскны харьцаа таарахгүй байна.')
        return cv2.resize(raw.astype(np.uint8),(img.shape[1],img.shape[0]),interpolation=cv2.INTER_NEAREST)
    if CLOUD_ONNX:
        from onnx_runtime import xray_guide
        return xray_guide(img)
    if 'pspnet' not in _cache:
        import torchxrayvision as xrv
        _cache['pspnet'] = xrv.baseline_models.chestx_det.PSPNet().eval()
        _cache['xrv'] = xrv
    sm, xrv = _cache['pspnet'], _cache['xrv']
    x = torch.tensor(xrv.datasets.normalize(cv2.resize(img, (512, 512)).astype(np.float32), 255)[None, None])
    with torch.no_grad():
        p = sm(x)[0].numpy()
    if p.min() < 0 or p.max() > 1:
        p = 1 / (1 + np.exp(-p))
    H, W = img.shape
    get = lambda t: cv2.resize((p[sm.targets.index(t)] > 0.5).astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0
    org = np.zeros((H, W), np.uint8)
    org[get('Right Lung')] = 1
    org[get('Left Lung')] = 2
    org[get('Heart')] = 3
    return org


def check(m, lo, hi, text):
    if not lo <= m.mean() <= hi:
        raise ValueError(text)


def analyze(path, kind, organ='элэг', out='result.png', progress=None, guide_path=None):
    progress = progress or (lambda _message: None)
    if kind not in ('xray', 'ct', 'mri', 'us'):
        raise ValueError('Төрөл нь xray, ct, mri, us-ийн аль нэг байна')
    if kind == 'xray':
        progress('Рентген зургийг уншиж, чиглүүлэгч маск бэлтгэж байна')
        img = read2d(path)
        H, W = img.shape
        org = xray_organs(img, guide_path)
        check(np.isin(org, (1, 2)), 0.08, 0.7, 'Уушги олдсонгүй. Цээжний урд талын рентген зураг оруулна уу')
        progress('Рентген AI загварыг ажиллуулж байна')
        m = model('xray')
        lab, p = predict(m, gray(img), small(org > 0), (H, W))
        organs = [{'mask': org == 1, 'mn': 'Баруун уушги', 'en': ''}, {'mask': org == 2, 'mn': 'Зүүн уушги', 'en': ''},
                  {'mask': org == 3, 'mn': 'Зүрх', 'en': ''}]
        return render(img, organs, lab, p, [(MN[n], n) for n in NAMES['xray']], out, 'Цээжний рентген', {NAMES['xray'].index('Cardiomegaly') + 1: 2})
    elif kind == 'mri':
        progress('MRI зургийг уншиж, тархины бүсийг ялгаж байна')
        img = read2d(path)
        brain = biggest(cv2.GaussianBlur(img, (5, 5), 0) > 15)
        check(brain, 0.1, 0.9, 'Тархи олдсонгүй. Хар дэвсгэртэй тархины MRI зүсэлт оруулна уу')
        progress('MRI AI загварыг ажиллуулж байна')
        m = model('mri')
        lab, p = predict(m, gray(img), small(brain), img.shape)
        labels = [('Хаван', ''), ('Идэвхгүй хавдар', ''), ('Идэвхтэй хавдар', '')]
        return render(img, [{'mask': brain, 'mn': 'Тархи', 'en': '', 'parts': ['урд', 'дунд', 'хойд']}], lab, p, labels, out, 'Тархины соронзон резонанс')
    elif kind == 'us':
        progress('Хэт авианы зургийг уншиж байна')
        img = read2d(path)
        fan = biggest(cv2.GaussianBlur(img, (15, 15), 0) > 10)
        check(fan, 0.1, 0.95, 'Сканы талбай олдсонгүй. Хэт авианы зураг оруулна уу')
        progress('Хэт авианы AI загварыг ажиллуулж байна')
        m = model('us')
        lab, p = predict(m, gray(img), small(fan), img.shape)
        lab = merge(lab, p)
        return render(img, [{'mask': fan, 'mn': 'Сканы талбай', 'en': ''}], lab, p, [('Хоргүй хавдар', ''), ('Хортой хавдар', '')], out, 'Хэт авиан шинжилгээ')
    elif kind == 'ct':
        progress('CT эзлэхүүнээс эрхтний чиглүүлэгч маск үүсгэж байна')
        if not path.endswith(('.nii', '.nii.gz')):
            raise ValueError('CT-г .nii эсвэл .nii.gz файлаар оруулна уу')
        if guide_path:
            seg=guide_path
        elif CLOUD_ONNX:
            raise ValueError('Онлайн CT шинжилгээнд ижил эзлэхүүний TotalSegmentator эрхтний маск .nii/.nii.gz шаардлагатай.')
        else:
            seg = os.path.join(tempfile.mkdtemp(), 'ts.nii.gz')
            executable = shutil.which('TotalSegmentator')
            bundled = os.path.join(os.path.dirname(sys.executable), 'TotalSegmentator.exe')
            if os.path.exists(bundled):
                executable = bundled
            if not executable:
                raise RuntimeError('TotalSegmentator executable not found.')
            roi_subset = [
                'spleen', 'kidney_right', 'kidney_left', 'gallbladder', 'liver',
                'stomach', 'pancreas', 'adrenal_gland_right', 'adrenal_gland_left',
                'lung_upper_lobe_left', 'lung_lower_lobe_left', 'lung_upper_lobe_right',
                'lung_middle_lobe_right', 'lung_lower_lobe_right', 'esophagus',
                'trachea', 'thyroid_gland', 'small_bowel', 'duodenum', 'colon',
                'urinary_bladder', 'prostate', 'heart', 'aorta', 'brain', 'skull',
            ]
            subprocess.run([
                executable, '-i', path, '-o', seg, '--fast', '--roi_subset',
                *roi_subset, '--ml',
            ], check=True)
        progress('CT дүрсний зүслэгүүдийг уншиж байна')
        source_nii, guide_nii = nib.load(path), nib.load(seg)
        if len(source_nii.shape)!=3 or source_nii.shape!=guide_nii.shape or not np.allclose(source_nii.affine,guide_nii.affine,atol=.01):
            raise ValueError('CT ба эрхтний маск ижил 3D хэмжээ, координаттай байх ёстой.')
        if CLOUD_ONNX and (np.prod(source_nii.shape)>16_000_000 or max(source_nii.shape[:2])>1024):
            raise ValueError('Онлайн CT туршилтын эзлэхүүн 16 сая воксель хүртэл, зүсэлт 1024 хүртэл байна.')
        source_nii=nib.as_closest_canonical(source_nii)
        guide_nii=nib.as_closest_canonical(guide_nii)
        min_area=max(24,int(.0005*source_nii.shape[0]*source_nii.shape[1]))
        all_ids=tuple(sorted({value for oids,_,_ in CT_ORGANS for value in oids}))
        scores=[]
        # Materialize each file once in bounded cloud volume; scan mask
        # slice-by-slice without constructing full boolean volumes per organ.
        ts=np.asarray(guide_nii.dataobj,dtype=np.float32)
        for zidx in range(ts.shape[2]):
            plane=ts[:,:,zidx]
            if not np.isfinite(plane).all() or plane.min()<0 or plane.max()>1000 or np.max(np.abs(plane-np.rint(plane)))>.001:
                raise ValueError('CT маск нь бүхэл тоон эрхтний ID-тай байх ёстой.')
        ts=ts.astype(np.int16)
        for zidx in range(ts.shape[2]):
            slice_mask=ts[:,:,zidx]
            areas=[int(np.isin(slice_mask,oids).sum()) for oids,_,_ in CT_ORGANS]
            scores.append((sum(v>min_area for v in areas),sum(areas)))
        z=max(range(len(scores)),key=scores.__getitem__)
        if scores[z][0]==0: raise ValueError('CT маскт танигдсан эрхтэн алга.')
        sl=(np.clip((np.asarray(source_nii.dataobj[:,:,z],dtype=np.float32)+200)/500,0,1)*255).astype(np.uint8)
        progress('CT AI загварыг ажиллуулж байна')
        m=model('ct')
        lab, p = predict(m, gray(sl), small(np.isin(ts[:, :, z], all_ids)), sl.shape)
        lab = merge(lab, p)
        rot = lambda a: np.ascontiguousarray(np.flip(np.rot90(a, axes=(-2, -1)), -1))
        organs = []
        for oids, mn, en in CT_ORGANS:
            mk = rot(np.isin(ts[:, :, z], oids))
            if mk.sum() > max(12, 0.00005 * mk.size):
                organs.append({'mask': mk, 'mn': mn, 'en': en, 'alpha': .27,
                               'parts': ['урд', 'дунд', 'хойд']})
        if not organs:
            raise ValueError('Энэ CT зүслэгт сегментчилсэн эрхтэн олдсонгүй.')
        findings_out = render(rot(sl), organs, rot(lab), rot(p), [MN[n] for n in NAMES['ct']], out, 'Компьютер томограф')
        with open(os.path.join(os.path.dirname(out), 'organs.json'), 'w', encoding='utf8') as f:
            json.dump([{'mn': o['mn'], 'en': o['en'], 'color': o['color'],
                        'area_px': int(o['mask'].sum()),
                        'area_pct': round(100 * float(o['mask'].sum()) / o['mask'].size, 2)}
                       for o in organs], f, ensure_ascii=False)
        return findings_out


