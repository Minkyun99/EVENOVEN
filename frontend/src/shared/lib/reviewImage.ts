const MAX_REVIEW_IMAGE_COUNT = 5;
const MAX_REVIEW_IMAGE_BYTES = 1024 * 1024; // 1MB
const MAX_IMAGE_DIMENSION = 1600;
const START_QUALITY = 0.9;
const MIN_QUALITY = 0.5;
const MAX_ATTEMPTS = 10;

function loadImageElement(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(file);
    const img = new Image();

    img.onload = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(img);
    };

    img.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      reject(new Error("이미지를 불러오지 못했습니다."));
    };

    img.src = objectUrl;
  });
}

function createCanvas(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

function canvasToBlob(
  canvas: HTMLCanvasElement,
  type: string,
  quality?: number
): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error("이미지 변환에 실패했습니다."));
          return;
        }
        resolve(blob);
      },
      type,
      quality
    );
  });
}

function getTargetDimensions(width: number, height: number) {
  if (width <= MAX_IMAGE_DIMENSION && height <= MAX_IMAGE_DIMENSION) {
    return { width, height };
  }

  const ratio = Math.min(
    MAX_IMAGE_DIMENSION / width,
    MAX_IMAGE_DIMENSION / height
  );

  return {
    width: Math.max(1, Math.round(width * ratio)),
    height: Math.max(1, Math.round(height * ratio)),
  };
}

function makeCompressedFileName(originalName: string) {
  const baseName = originalName.replace(/\.[^.]+$/, "") || "review-image";
  return `${baseName}.webp`;
}

export async function compressReviewImage(file: File): Promise<File> {
  if (!file.type.startsWith("image/")) {
    throw new Error("이미지 파일만 업로드할 수 있습니다.");
  }

  if (file.size <= MAX_REVIEW_IMAGE_BYTES) {
    return file;
  }

  const image = await loadImageElement(file);
  let { width, height } = getTargetDimensions(image.width, image.height);
  let quality = START_QUALITY;

  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
    const canvas = createCanvas(width, height);
    const context = canvas.getContext("2d");

    if (!context) {
      throw new Error("브라우저에서 이미지 압축을 지원하지 않습니다.");
    }

    context.clearRect(0, 0, width, height);
    context.drawImage(image, 0, 0, width, height);

    const blob = await canvasToBlob(canvas, "image/webp", quality);

    if (blob.size <= MAX_REVIEW_IMAGE_BYTES) {
      return new File([blob], makeCompressedFileName(file.name), {
        type: "image/webp",
        lastModified: Date.now(),
      });
    }

    if (quality > MIN_QUALITY) {
      quality = Math.max(MIN_QUALITY, quality - 0.1);
    } else {
      width = Math.max(800, Math.round(width * 0.85));
      height = Math.max(800, Math.round(height * 0.85));
    }
  }

  throw new Error(
    "이미지를 1MB 이하로 압축하지 못했습니다. 다른 이미지를 선택해주세요."
  );
}

export async function prepareReviewImages(
  files: File[],
  existingCount = 0
): Promise<File[]> {
  const imageFiles = files.filter((file) => file.type.startsWith("image/"));

  if (!imageFiles.length) {
    return [];
  }

  if (existingCount + imageFiles.length > MAX_REVIEW_IMAGE_COUNT) {
    throw new Error(
      `이미지는 최대 ${MAX_REVIEW_IMAGE_COUNT}장까지 업로드할 수 있습니다.`
    );
  }

  const compressedFiles = await Promise.all(
    imageFiles.map((file) => compressReviewImage(file))
  );

  for (const compressedFile of compressedFiles) {
    if (compressedFile.size > MAX_REVIEW_IMAGE_BYTES) {
      throw new Error("압축 후에도 1MB를 초과하는 이미지가 있습니다.");
    }
  }

  return compressedFiles;
}

export const REVIEW_IMAGE_LIMITS = {
  maxCount: MAX_REVIEW_IMAGE_COUNT,
  maxBytes: MAX_REVIEW_IMAGE_BYTES,
  maxMb: 1,
};