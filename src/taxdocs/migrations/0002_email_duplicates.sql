-- Nachrichten mit gleicher Message-ID, aber anderen Rohbytes (z. B. andere X-Gmail-Labels) werden
-- weiterhin gespeichert, aber als Dublette der zuerst erfassten Nachricht markiert.
ALTER TABLE emails ADD COLUMN duplicate_of_email_id INTEGER REFERENCES emails(id);
CREATE INDEX idx_emails_duplicate_of ON emails(duplicate_of_email_id);
