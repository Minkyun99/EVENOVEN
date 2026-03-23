import { REVIEW_IMAGE_LIMITS } from "./reviewImage";

export interface CloudinaryUploadResponse {
  asset_id?: string;
  public_id?: string;
  secure_url?: string;
}

const CLOUD_NAME = import.meta.env.VITE_CLOUDINARY_CLOUD_NAME;
const UPLOAD_PRESET = import.meta.env.VITE_CLOUDINARY_UPLOAD_PRESET;

export async function uploadImageToCloudinary(file: File): Promise<string> {
  if (!CLOUD_NAME || !UPLOAD_PRESET) {
    throw new Error(
      "Cloudinary 환경 변수가 설정되지 않았습니다. VITE_CLOUDINARY_CLOUD_NAME / VITE_CLOUDINARY_UPLOAD_PRESET 값을 확인해주세요."
    );
  }

  if (!file.type.startsWith("image/")) {
    throw new Error("이미지 파일만 업로드할 수 있습니다.");
  }

  if (file.size > REVIEW_IMAGE_LIMITS.maxBytes) {
    throw new Error("업로드 이미지가 1MB를 초과합니다.");
  }

  const formData = new FormData();
  formData.append("file", file);
  formData.append("upload_preset", UPLOAD_PRESET);

  const response = await fetch(
    `https://api.cloudinary.com/v1_1/${CLOUD_NAME}/image/upload`,
    {
      method: "POST",
      body: formData,
    }
  );

  if (!response.ok) {
    const errorText = await response.text().catch(() => "");
    throw new Error(`Cloudinary 업로드 실패: ${errorText || response.status}`);
  }

  const data: CloudinaryUploadResponse = await response.json();

  if (!data.secure_url) {
    throw new Error("Cloudinary 응답에 secure_url이 없습니다.");
  }

  return data.secure_url;
}

export async function uploadImagesToCloudinary(
  files: File[]
): Promise<string[]> {
  if (!files.length) return [];
  return Promise.all(files.map(uploadImageToCloudinary));
}