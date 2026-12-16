UPDATE "Product"
SET "imageGallery" = "galleryUrls"
WHERE cardinality("imageGallery") = 0
  AND cardinality("galleryUrls") > 0;
