import { useEffect, useState } from "react";

export type AvatarSize = "sm" | "md" | "lg" | "xl";

interface CharacterAvatarProps {
  imageUrl?: string | null;
  name: string;
  size?: AvatarSize;
  className?: string;
}

function getInitials(name: string): string {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "?";
}

export function CharacterAvatar({
  imageUrl,
  name,
  size = "md",
  className = "",
}: CharacterAvatarProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [imageUrl]);

  const cleanName = name.trim() || "Character";
  const hasImage = Boolean(imageUrl && imageUrl.trim()) && !failed;

  return (
    <span className={`char-avatar char-avatar-${size} ${className}`.trim()}>
      {hasImage ? (
        <img
          src={imageUrl!.trim()}
          alt={`${cleanName} portrait`}
          className="char-avatar-img"
          loading="lazy"
          onError={() => setFailed(true)}
        />
      ) : (
        <span className="char-avatar-fallback" aria-hidden="true">
          {getInitials(cleanName)}
        </span>
      )}
    </span>
  );
}
