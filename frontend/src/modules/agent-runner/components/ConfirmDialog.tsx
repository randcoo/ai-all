import { Modal } from "../../../shared/components/Modal";
import { Icon } from "../../../shared/components/Icon";

interface ConfirmDialogProps {
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => void;
  onClose: () => void;
}

export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  return (
    <Modal title={title} onClose={onClose}>
      <div className="confirm-dialog-content">
        <span className="confirm-dialog-icon"><Icon name="alert" size={22} /></span>
        <p>{description}</p>
      </div>
      <div className="modal-actions">
        <button className="button button-secondary" onClick={onClose}>
          Cancel
        </button>
        <button className="button button-primary" onClick={onConfirm} autoFocus>
          <Icon name="check" size={15} />
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
