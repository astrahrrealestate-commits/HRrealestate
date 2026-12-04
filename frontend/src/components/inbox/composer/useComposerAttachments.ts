"use client";

import { useRef, useState } from "react";
import { uploadThreadAttachment, type UploadedThreadAttachment } from "@/lib/api";

/** Files attached to the reply: uploaded to the case (and Drive) as soon as they are picked or dropped. */
export function useComposerAttachments(caseId: string | undefined, key: string) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [attachments, setAttachments] = useState<UploadedThreadAttachment[]>([]);
  const [isUploadingAttachment, setIsUploadingAttachment] = useState(false);
  const [attachError, setAttachError] = useState<string | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState(false);

  const handleFilesSelected = async (files: FileList | File[] | null) => {
    const list = files ? Array.from(files) : [];
    const targetCaseId = caseId || key;
    if (list.length === 0 || !targetCaseId) return;
    setIsUploadingAttachment(true);
    setAttachError(null);
    for (const file of list) {
      const res = await uploadThreadAttachment(targetCaseId, file);
      if (res.ok && res.attachmentId) {
        setAttachments((prev) =>
          prev.some((a) => a.attachmentId === res.attachmentId) ? prev : [...prev, res]
        );
      } else {
        setAttachError(res.problem || `Failed to upload ${file.name}`);
      }
    }
    setIsUploadingAttachment(false);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  return {
    fileInputRef,
    attachments,
    setAttachments,
    isUploadingAttachment,
    attachError,
    setAttachError,
    isDraggingFile,
    setIsDraggingFile,
    handleFilesSelected,
  };
}
