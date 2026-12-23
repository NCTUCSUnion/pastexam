// Keep in step with backend/app/api/services/attachments.py
export const MAX_ATTACHMENTS = 20
export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
export const ATTACHMENT_EXTENSIONS = (
  '.pka .pkt .c .cc .cpp .h .hpp .java .py .ipynb .js .sh .sql .m .r .s .asm ' +
  '.v .sv .vhd .txt .md .csv .json .in .out'
).split(' ')
