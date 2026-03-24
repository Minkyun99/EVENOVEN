export const DEFAULT_PROFILE_NICKNAME = "달달한 단팥빵";

export const getDisplayNickname = (nickname?: string | null) =>
  nickname && nickname.trim().length > 0 ? nickname : DEFAULT_PROFILE_NICKNAME;
