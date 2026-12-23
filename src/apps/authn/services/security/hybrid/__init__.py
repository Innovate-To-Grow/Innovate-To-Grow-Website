"""The hybrid post-quantum key pairs that encrypt passwords in transit: rotation on the same schedule as the RSA keys
(``kem_manager``), decrypting a submitted password (``decryption``) and logging which scheme each request used while
RSA stays accepted (``transport_log``). The RSA path (``..rsa``) is unchanged and stays the fallback for browsers that
cannot use the hybrid scheme."""
